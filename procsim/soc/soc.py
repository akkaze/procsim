from procsim.core.clock import Clock
from procsim.cpu.processor import Processor, ProcessorOptions
from procsim.memory import AXI4MemoryPort, MainMemory, TimedMemory


class SoC:
    """Single-core RV32IM/RV32F/RVV SoC: AXI interconnect, DRAM, and one CPU.

    The SoC owns the system clock, AXI port, main memory, and timed memory
    path. The CPU owns its register file and L1I/L1D caches.
    """

    def __init__(self, program, config, options=None):
        self.program = program
        self.config = config
        self.options = options or ProcessorOptions()

        self.clock = Clock(config['cpu']['frequency_mhz'])

        self.axi = AXI4MemoryPort(config['axi'], config['dram']['access_size_bytes'])
        self.main_memory = MainMemory(program.memory, config['dram'])
        self.main_memory.connect(self.axi)
        self.memory = TimedMemory(self.main_memory, self.axi, self.clock)

        # AXI 先于 MainMemory 注册，使 DRAM 响应从后续 AXI 时钟沿开始处理。
        self.clock.register(self.axi, config['axi']['frequency_mhz'])
        self.clock.register(self.main_memory, config['dram']['frequency_mhz'])

        self.processor = Processor(program, config, self.clock,
                                   backing=self.main_memory,
                                   memory=self.memory,
                                   options=self.options)

    def tick(self):
        """Advance one CPU cycle."""
        self.clock.tick()

    def console_output(self):
        return self.processor.console_output()

    def finalize(self):
        self.main_memory.finalize()
