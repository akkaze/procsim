from procsim.core.clocked import Clocked
from procsim.memory.ramulator2 import Ramulator2


class MainMemory(Clocked):
    """Unified byte-addressed main memory with Ramulator2 timing.

    Instructions and data share one address space and one Ramulator2 backend.
    """

    def __init__(self, data_memory, config):
        self.data_memory = data_memory
        self.axi = None
        self.ramulator = Ramulator2(config, self)

    def connect(self, axi):
        self.axi = axi
        axi.connect(self)

    def send(self, uid, address, is_write, size_bytes):
        return self.ramulator.send(uid, address, is_write, size_bytes)

    def dram_complete(self, burst_id):
        self.axi.dram_complete(burst_id)

    def __len__(self):
        return len(self.data_memory)

    def __getitem__(self, address):
        return self.data_memory[address]

    def __setitem__(self, address, value):
        self.data_memory[address] = value

    def read(self, address, size):
        """Read size bytes from the unified address space."""
        return self.data_memory.read(address, size)

    def write(self, address, value, size):
        """Write size bytes into the unified address space."""
        self.data_memory.write(address, value, size)

    @property
    def memory(self) -> dict:
        return self.data_memory.memory

    def operate(self):
        self.ramulator.operate()

    def trigger(self):
        self.ramulator.trigger()

    def finalize(self):
        self.ramulator.finalize()

    @property
    def n_read_transactions(self) -> int:
        return self.ramulator.n_read_transactions

    @property
    def n_write_transactions(self) -> int:
        return self.ramulator.n_write_transactions

    @property
    def frequency_mhz(self) -> float:
        """DRAM clock frequency derived from the timing preset (MHz)."""
        return self.ramulator.frequency_mhz

    @property
    def transaction_bytes(self) -> int:
        return self.ramulator.transaction_bytes

    @property
    def stats(self) -> object:
        return self.ramulator.stats
