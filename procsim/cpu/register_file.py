from procsim.core.clocked import Clocked
from procsim.core.logging import get_logger
from procsim.core.register import Register

log = get_logger('register_file')


class RegisterFile(Clocked):
    """Banked scalar registers with an independently accessed PC.

    Registers are assigned to banks by register index modulo ``n_banks``. Each
    bank has independent read and write ports. ``None`` ports means unlimited
    bandwidth for architectural unit tests.

    Args:
        n_gpr_registers: Number of registers with the configured prefix.
        gpr_prefix: Prefix added to each register index.
        init_values: {register_name: value} dict of initial values.
        n_banks: Number of banks. (default 1)
        read_ports: Read ports per bank, or None for unlimited. (default None)
        write_ports: Write ports per bank, or None for unlimited. (default None)
    """

    def __init__(self, n_gpr_registers, gpr_prefix='r', init_values=None,
                 n_banks=1, read_ports=None, write_ports=None):
        super().__init__()
        self.prefix = gpr_prefix
        self.n_gpr_registers = n_gpr_registers
        self.registers = {gpr_prefix + str(i): Register()
                          for i in range(n_gpr_registers)}
        self.registers['pc'] = Register()
        self.configure(n_banks, read_ports, write_ports)
        if init_values is not None:
            for name, value in init_values.items():
                self[name] = value

    def configure(self, n_banks=1, read_ports=None, write_ports=None):
        """Configure banking and port limits while preserving Register values."""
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
        for index, name in enumerate(name for name in self.registers
                                     if name != 'pc'):
            bank = index % n_banks
            self.banks[bank][name] = self.registers[name]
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
        """Atomically read GPRs, or return None when any bank lacks a port.

        A call is one arbitration request, normally all architectural reads for
        one instruction. A rejected request consumes no ports, so the caller can
        retain and retry the complete request on a later cycle.
        """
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
            log.debug('register_file.read_denied',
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
        log.debug('register_file.read',
                  registers=names,
                  values=values,
                  banks=tuple(self._bank_by_register[name] for name in names))
        return values

    def request_write(self, name, value):
        """Write a GPR if its bank has a free write port."""
        bank = self._bank_by_register[name]
        self.n_write_requests += 1
        if (self.write_ports is not None
                and self._write_used[bank] >= self.write_ports):
            self.n_write_denied += 1
            self.n_write_conflicts += 1
            self.n_bank_write_conflicts[bank] += 1
            log.debug('register_file.write_denied',
                      register=name,
                      value=value,
                      bank=bank,
                      used=self._write_used[bank],
                      ports=self.write_ports)
            return False

        self._write_used[bank] += 1
        self.registers[name].write(value)
        self.n_write_accepted += 1
        log.debug('register_file.write', register=name, value=value, bank=bank)
        return True

    def operate(self):
        pass

    def trigger(self):
        """Start a new local RegisterFile cycle and release all ports."""
        self._read_used = [0] * self.n_banks
        self._write_used = [0] * self.n_banks

    def __eq__(self, other):
        """Return True if all Register names and values, including pc, are equal."""
        return self.registers == other.registers

    def __getitem__(self, name):
        """Get a value directly; pipeline GPR accesses must use request_read."""
        return self.registers[name].read()

    def __setitem__(self, name, value):
        """Set a value directly; pipeline GPR accesses must use request_write."""
        self.registers[name].write(value)

    def __len__(self):
        """Return the number of Registers in the RegisterFile."""
        return len(self.registers)

    def __repr__(self):
        return ('RegisterFile(%d, gpr_prefix=%r, init_values=%r, n_banks=%r, '
                'read_ports=%r, write_ports=%r)'
                % (self.n_gpr_registers, self.prefix, self.registers,
                   self.n_banks, self.read_ports, self.write_ports))
