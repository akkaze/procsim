from procsim.core.clocked import Clocked
from procsim.core.logging import get_logger
from procsim.core.register import Register

log = get_logger('fp_register_file')


class FpRegisterFile(Clocked):
    """Independent FP register storage with banks, ports, and statistics.

    Registers expose one 32-bit IEEE 754 bit pattern each, so the wider
    pipeline keeps treating floating-point values as integers.
    """

    def __init__(self, n_registers=32, init_values=None, n_banks=1,
                 read_ports=None, write_ports=None):
        super().__init__()
        self.n_registers = n_registers
        self.registers = {'f%d' % index: Register()
                          for index in range(n_registers)}
        self.configure(n_banks, read_ports, write_ports)
        if init_values is not None:
            for name, value in init_values.items():
                self[name] = value

    def configure(self, n_banks=1, read_ports=None, write_ports=None):
        if n_banks < 1:
            raise ValueError('n_banks must be >= 1')
        if read_ports is not None and read_ports < 1:
            raise ValueError('read_ports must be >= 1 or None')
        if write_ports is not None and write_ports < 1:
            raise ValueError('write_ports must be >= 1 or None')

        self.n_banks = n_banks
        self.read_ports = read_ports
        self.write_ports = write_ports
        self.banks = [{} for _ in range(n_banks)]
        self._bank_by_register = {}
        for index, (name, register) in enumerate(self.registers.items()):
            bank = index % n_banks
            self.banks[bank][name] = register
            self._bank_by_register[name] = bank

        self._read_used = [0] * n_banks
        self._write_used = [0] * n_banks
        self.n_bank_read_conflicts = [0] * n_banks
        self.n_bank_write_conflicts = [0] * n_banks
        self.n_read_requests = 0
        self.n_read_accepted = 0
        self.n_read_denied = 0
        self.n_read_operands = 0
        self.n_read_conflicts = 0
        self.n_write_requests = 0
        self.n_write_accepted = 0
        self.n_write_denied = 0
        self.n_write_conflicts = 0

    @property
    def n_denied(self) -> int:
        return self.n_read_denied + self.n_write_denied

    @property
    def n_conflicts(self) -> int:
        return self.n_read_conflicts + self.n_write_conflicts

    def request_read(self, names):
        """Atomically read FP operands when every required bank has ports."""
        names = tuple(names)
        if not names:
            return {}
        requirements = [0] * self.n_banks
        for name in names:
            requirements[self._bank_by_register[name]] += 1

        self.n_read_requests += 1
        conflicts = 0
        for bank, required in enumerate(requirements):
            if (self.read_ports is not None
                    and self._read_used[bank] + required > self.read_ports):
                self.n_bank_read_conflicts[bank] += 1
                conflicts += 1
        if conflicts:
            self.n_read_denied += 1
            self.n_read_conflicts += conflicts
            log.debug('fp_register_file.read_denied',
                      registers=names,
                      requirements=tuple(requirements),
                      used=tuple(self._read_used),
                      ports=self.read_ports)
            return None

        for bank, required in enumerate(requirements):
            self._read_used[bank] += required
        self.n_read_accepted += 1
        self.n_read_operands += len(names)
        values = {name: self.registers[name].read() for name in names}
        log.debug('fp_register_file.read', registers=names, values=values)
        return values

    def request_write(self, name, value):
        bank = self._bank_by_register[name]
        self.n_write_requests += 1
        if (self.write_ports is not None
                and self._write_used[bank] >= self.write_ports):
            self.n_write_denied += 1
            self.n_write_conflicts += 1
            self.n_bank_write_conflicts[bank] += 1
            log.debug('fp_register_file.write_denied',
                      register=name, bank=bank)
            return False

        self._write_used[bank] += 1
        self.registers[name].write(value)
        self.n_write_accepted += 1
        log.debug('fp_register_file.write', register=name, value=value,
                  bank=bank)
        return True

    def operate(self):
        pass

    def trigger(self):
        self._read_used = [0] * self.n_banks
        self._write_used = [0] * self.n_banks

    def __getitem__(self, name):
        return self.registers[name].read()

    def __setitem__(self, name, value):
        self.registers[name].write(value)

    def __len__(self):
        return len(self.registers)

    def __eq__(self, other):
        return self.registers == other.registers
