import unittest

from rv_asm import assemble_source
from procsim.backend.units.integer_unit import IntegerUnit
from procsim.backend.queues.load_store_queue import LoadStoreQueue
from procsim.backend.reorder_buffer import ReorderBuffer
from procsim.backend.queues.reservation_station import ReservationStation
from procsim.config import load_config
from procsim.core.clock import Clock
from procsim.core.end_of_program import EndOfProgram
from procsim.core.pipeline_timing import PipelineTiming
from procsim.cpu.register_file import RegisterFile
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode
from procsim.memory.sparse import SparseMemory
from procsim.program import ElfProgram
from procsim.soc import SoC
from test.backend.bus_log import BusLog


class TestIntegration(unittest.TestCase):

    def setUp(self):
        self.clock = Clock()
        self.bus = BusLog()

        self.memory = SparseMemory()

        self.rf = RegisterFile(32, 'x',
                               init_values={'x1': 1, 'x2': 0, 'x3': 3})
        iu1 = IntegerUnit(self.bus)
        iu2 = IntegerUnit(self.bus)
        iu3 = IntegerUnit(self.bus)

        rs = ReservationStation()
        rs.register(iu1)
        rs.register(iu2)
        rs.register(iu3)

        lsq = LoadStoreQueue(self.memory, self.bus)

        timing = PipelineTiming.from_config(load_config(None))
        self.rob = ReorderBuffer(self.rf, rs, lsq, timing=timing)

        self.clock.register(self.rob)
        self.clock.register(lsq)
        self.clock.register(rs)
        self.clock.register(iu3)
        self.clock.register(iu2)
        self.clock.register(iu1)

        self.bus.subscribe(self.rob)
        self.bus.subscribe(rs)
        self.bus.subscribe(lsq)

    def test_straightline_integration(self):
        instructions = [
            RiscvInstruction(Opcode.ADD, 0x00, rd=4, rs1=1, rs2=3),
            RiscvInstruction(Opcode.SW, 0x04, rs1=2, rs2=4, imm=0),
            RiscvInstruction(Opcode.LW, 0x08, rd=5, rs1=2, imm=0),
            RiscvInstruction(Opcode.ADDI, 0x0c, rd=5, rs1=5, imm=1),
            RiscvInstruction(Opcode.SW, 0x10, rs1=2, rs2=5, imm=4),
        ]
        for ins in instructions:
            self.rob.feed(ins)

        # Enough clock ticks to ensure completion.
        for _ in range(100):
            self.clock.tick()

        self.assertEqual(self.rf['x4'], 4)
        self.assertEqual(self.rf['x5'], 5)
        self.assertEqual(self.memory.read(0, 4), 4)
        self.assertEqual(self.memory.read(4, 4), 5)

    def test_speculative_memory_order_replay_end_to_end(self):
        source = '''
    .section .text
    .globl _start
_start:
    la t2, value
    li t3, 42
    li t0, 0
''' + '    addi t0, t0, 1\n' * 12 + '''
    li t1, 12
    beq t0, t1, ordered
    ebreak
ordered:
    sw t3, 0(t2)
    lw a0, 0(t2)
    ebreak
    .section .data
    .align 2
value:
    .word 7
'''
        assembled = assemble_source(source)
        memory = SparseMemory()
        memory.write(assembled.text_base,
                     int.from_bytes(assembled.text, 'little'),
                     len(assembled.text))
        memory.write(assembled.data_base,
                     int.from_bytes(assembled.data, 'little'),
                     len(assembled.data))
        program = ElfProgram(
            memory, assembled.entry, 0x7ffffff0,
            [(assembled.text_base,
              assembled.text_base + len(assembled.text))])
        config = load_config(None)
        # Exercise the replay path rather than store-to-load forwarding.
        config['load_store_queue']['data_forwarding'] = False
        soc = SoC(program, config)
        try:
            completed = False
            for _ in range(1000):
                try:
                    soc.tick()
                except EndOfProgram:
                    completed = True
                    break
            self.assertTrue(completed, 'memory-order replay deadlocked')
            self.assertEqual(soc.processor.register_file['x10'], 42)
            self.assertEqual(memory.read(assembled.data_base, 4), 42)
            self.assertEqual(
                soc.processor.reorder_buffer.n_memory_order_violations, 1)
        finally:
            soc.finalize()

    def test_bottleneck_profiler_samples_every_cycle(self):
        source = '''
    .section .text
    .globl _start
_start:
    li t0, 3
    li t1, 0
loop:
    addi t1, t1, 1
    blt t1, t0, loop
    mv a0, t1
    ebreak
'''
        assembled = assemble_source(source)
        memory = SparseMemory()
        memory.write(assembled.text_base,
                     int.from_bytes(assembled.text, 'little'),
                     len(assembled.text))
        program = ElfProgram(
            memory, assembled.entry, 0x7ffffff0,
            [(assembled.text_base,
              assembled.text_base + len(assembled.text))])
        soc = SoC(program, load_config(None))
        try:
            for _ in range(1000):
                try:
                    soc.tick()
                except EndOfProgram:
                    break
            profiler = soc.bottleneck
            self.assertGreater(profiler.total, 0)
            self.assertLessEqual(profiler.total, soc.clock.n_ticks)
            self.assertEqual(profiler.total, sum(profiler.counts.values()))
            self.assertTrue(profiler.summary())
        finally:
            soc.finalize()
