class TimedMemory:
    """Timed path from the CPU caches to the AXI port.

    The backing store supplies architectural data while AXI models the
    request/response latency. Requests are completed asynchronously by the
    clocked AXI port.
    """

    is_timed = True

    def __init__(self, backing, axi, clock):
        self.backing = backing
        self.axi = axi
        self.clock = clock
        self.issue_cycles = {}
        self.n_reads = 0
        self.n_writes = 0
        self.total_latency_cpu_cycles = 0

    def __len__(self):
        return len(self.backing)

    def read(self, address, size=4):
        return self.backing.read(address, size)

    def write(self, address, value, size=4):
        self.backing.write(address, value, size)

    def request(self, instruction, size_bytes=None):
        if not self.axi.accept(instruction, size_bytes):
            return False
        self.issue_cycles[instruction.uid] = self.clock.n_ticks
        if instruction.is_write:
            self.n_writes += 1
        else:
            self.n_reads += 1
        return True

    def beat_complete(self, instruction, address, size_bytes=4):
        return self.axi.beat_complete(instruction.uid, address, size_bytes)

    def complete(self, instruction):
        if not self.axi.complete(instruction.uid):
            return False
        self.total_latency_cpu_cycles += (
            self.clock.n_ticks - self.issue_cycles.pop(instruction.uid))
        return True

    @property
    def average_latency_cpu_cycles(self) -> float:
        completed = self.n_reads + self.n_writes - len(self.issue_cycles)
        return (self.total_latency_cpu_cycles / completed) if completed else 0.0
