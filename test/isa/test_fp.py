import struct
import unittest

from rv_asm import assemble_source

from procsim.backend.units.fp_unit import FpUnit
from procsim.backend.queues.load_store_queue import LoadStoreQueue
from procsim.backend.reorder_buffer import ReorderBuffer
from procsim.backend.queues.reservation_station import ReservationStation
from procsim.config import load_config
from procsim.core.clock import Clock
from procsim.core.end_of_program import EndOfProgram
from procsim.core.pipeline_timing import PipelineTiming
from procsim.cpu.fp_register_file import FpRegisterFile
from procsim.cpu.register_file import RegisterFile
from procsim.isa.decoder import decode_instruction
from procsim.isa.fp import (
    CANONICAL_NAN,
    FloatState,
    Fflag,
    FpResult,
    fp_add,
    fp_classify,
    fp_compare,
    fp_div,
    fp_fma,
    fp_from_int,
    fp_min,
    fp_mul,
    fp_sqrt,
    fp_to_int,
)
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode
from procsim.memory.sparse import SparseMemory
from procsim.program import ElfProgram
from procsim.soc import SoC
from test.backend.bus_log import BusLog


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


def value(bit_pattern):
    return struct.unpack('<f', struct.pack('<I', bit_pattern))[0]


class TestFloatState(unittest.TestCase):

    def test_fcsr_fields(self):
        state = FloatState()
        self.assertEqual(state.fcsr, 0)
        state.frm = 3
        state.fflags = Fflag.NX | Fflag.DZ
        self.assertEqual(state.frm, 3)
        self.assertEqual(state.fflags, Fflag.NX | Fflag.DZ)
        self.assertEqual(state.fcsr, 0x69)
        state.write_fcsr(0xfff)
        self.assertEqual(state.frm, 7)
        self.assertEqual(state.fflags, 0x1f)
        state.reset()
        self.assertEqual(state.fcsr, 0)


class TestFloatSemantics(unittest.TestCase):

    def test_exact_arithmetic_sets_no_flags(self):
        for operation, expected in ((lambda: fp_add(bits(1.5), bits(2.25)), 3.75),
                                    (lambda: fp_add(bits(1.5), bits(2.25), True), -0.75),
                                    (lambda: fp_mul(bits(1.5), bits(2.25)), 3.375),
                                    (lambda: fp_div(bits(3.0), bits(2.0)), 1.5),
                                    (lambda: fp_sqrt(bits(4.0)), 2.0)):
            with self.subTest(expected=expected):
                result = operation()
                self.assertEqual(value(result.value), expected)
                self.assertEqual(result.flags, 0)

    def test_inexact_results_set_nx(self):
        for result in (fp_div(bits(1.0), bits(3.0)),
                       fp_sqrt(bits(2.0)),
                       fp_from_int(16777217)):
            self.assertTrue(value(result.value) != 0)
        self.assertEqual(fp_div(bits(1.0), bits(3.0)).flags, Fflag.NX)
        self.assertEqual(fp_sqrt(bits(2.0)).flags, Fflag.NX)
        self.assertEqual(fp_from_int(16777217).flags, Fflag.NX)

    def test_overflow_sets_of_and_nx(self):
        result = fp_mul(bits(2.0 ** 127), bits(2.0))
        self.assertEqual(result.value, 0x7f800000)
        self.assertEqual(result.flags, Fflag.OF | Fflag.NX)

    def test_invalid_operations(self):
        for result in (
                fp_add(bits(float('inf')), bits(float('-inf'))),
                fp_mul(bits(0.0), bits(float('inf'))),
                fp_div(bits(0.0), bits(0.0)),
                fp_sqrt(bits(-1.0))):
            self.assertEqual(result.value, CANONICAL_NAN)
            self.assertEqual(result.flags, Fflag.NV)

    def test_quiet_nan_does_not_raise_invalid(self):
        result = fp_add(0x7fc00000, bits(1.0))
        self.assertEqual(result.value, CANONICAL_NAN)
        self.assertEqual(result.flags, 0)
        result = fp_add(0x7f800001, bits(1.0))
        self.assertEqual(result.value, CANONICAL_NAN)
        self.assertEqual(result.flags, Fflag.NV)

    def test_divide_by_zero(self):
        result = fp_div(bits(1.0), bits(0.0))
        self.assertEqual(result.value, 0x7f800000)
        self.assertEqual(result.flags, Fflag.DZ)

    def test_subnormal_operands_are_normalized(self):
        self.assertEqual(fp_div(0x0023b682, 0x36a80bdf).value, 0x08599e62)
        self.assertEqual(fp_div(bits(-(2.0 ** -140)), bits(2.0)).value,
                         bits(-(2.0 ** -141)))
        self.assertEqual(fp_mul(bits(2.0 ** -70), bits(2.0 ** -70)).value, 512)
        self.assertEqual(fp_add(bits(2.0 ** -149), bits(2.0 ** -149)).value,
                         bits(2.0 ** -148))

    def test_fused_multiply_add(self):
        cases = (
            ((False, False), 4.375),
            ((False, True), 2.375),
            ((True, False), -2.375),
            ((True, True), -4.375),
        )
        for (negate_product, negate_addend), expected in cases:
            with self.subTest(expected=expected):
                result = fp_fma(
                    bits(1.5), bits(2.25), bits(1.0),
                    negate_product=negate_product,
                    negate_addend=negate_addend)
                self.assertEqual(value(result.value), expected)
                self.assertEqual(result.flags, 0)

    def test_min_max_follow_riscv_nan_and_zero_rules(self):
        self.assertEqual(fp_min(0x7fc00000, bits(1.0)).value, bits(1.0))
        self.assertEqual(fp_min(bits(1.0), 0x7fc00000).value, bits(1.0))
        self.assertEqual(fp_min(0x7f800001, bits(1.0)).flags, Fflag.NV)
        self.assertEqual(fp_min(0x7fc00000, 0x7fc00000).value, CANONICAL_NAN)
        self.assertEqual(fp_min(bits(-0.0), bits(0.0)).value, bits(-0.0))
        self.assertEqual(fp_min(bits(-0.0), bits(0.0), is_max=True).value,
                         bits(0.0))
        self.assertEqual(fp_min(bits(1.0), bits(2.0)).value, bits(1.0))
        self.assertEqual(fp_min(bits(1.0), bits(2.0), is_max=True).value,
                         bits(2.0))

    def test_compare(self):
        self.assertEqual(fp_compare(bits(1.0), bits(1.0), Opcode.FEQ_S),
                         FpResult(1, Fflag(0)))
        self.assertEqual(fp_compare(0x7fc00000, bits(1.0), Opcode.FEQ_S),
                         FpResult(0, Fflag(0)))
        self.assertEqual(fp_compare(0x7fc00000, bits(1.0), Opcode.FLT_S),
                         FpResult(0, Fflag.NV))
        self.assertEqual(fp_compare(bits(1.0), bits(2.0), Opcode.FLE_S),
                         FpResult(1, Fflag(0)))
        self.assertEqual(fp_compare(bits(-0.0), bits(0.0), Opcode.FEQ_S).value, 1)

    def test_classify(self):
        cases = {
            bits(float('-inf')): 0x001,
            bits(-2.0 ** -130): 0x002,
            bits(-1.0): 0x004,
            bits(-0.0): 0x008,
            bits(0.0): 0x010,
            bits(2.0 ** -130): 0x020,
            bits(1.0): 0x040,
            bits(float('inf')): 0x080,
            0x7f800001: 0x100,
            0x7fc00000: 0x200,
        }
        for bit_pattern, expected in cases.items():
            with self.subTest(bits=hex(bit_pattern)):
                self.assertEqual(fp_classify(bit_pattern), expected)

    def test_float_to_integer_rounding_and_saturation(self):
        self.assertEqual(fp_to_int(bits(2.5)).value, 2)
        self.assertEqual(fp_to_int(bits(3.5)).value, 4)
        self.assertEqual(fp_to_int(bits(-2.5)).value, (-2) & 0xffffffff)
        self.assertEqual(fp_to_int(bits(8.4375)),
                         FpResult(8, Fflag.NX))
        self.assertEqual(fp_to_int(0x7fc00000), FpResult(0x7fffffff, Fflag.NV))
        self.assertEqual(fp_to_int(bits(float('inf'))),
                         FpResult(0x7fffffff, Fflag.NV))
        self.assertEqual(fp_to_int(bits(-float('inf'))),
                         FpResult(0x80000000, Fflag.NV))
        self.assertEqual(fp_to_int(bits(2.0 ** 31)),
                         FpResult(0x7fffffff, Fflag.NV))
        self.assertEqual(fp_to_int(bits(-(2.0 ** 31))),
                         FpResult(0x80000000, Fflag(0)))
        self.assertEqual(fp_to_int(bits(2.0 ** 32), unsigned=True),
                         FpResult(0xffffffff, Fflag.NV))
        self.assertEqual(fp_to_int(bits(-1.5), unsigned=True),
                         FpResult(0, Fflag.NV))

    def test_integer_to_float(self):
        self.assertEqual(value(fp_from_int((-3) & 0xffffffff).value), -3.0)
        self.assertEqual(value(fp_from_int(0xffffffff, unsigned=True).value),
                         4294967296.0)
        self.assertEqual(fp_from_int(3).flags, 0)


class TestFloatDecode(unittest.TestCase):

    def check(self, word, op, **fields):
        instruction = decode_instruction(word)
        self.assertEqual(instruction.op, op)
        for name, expected in fields.items():
            self.assertEqual(getattr(instruction, name), expected,
                             '%s differs for 0x%08x' % (name, word))
        return instruction

    def test_arithmetic_and_register_prefixes(self):
        self.check(0x0020f1d3, Opcode.FADD_S, rd='f3', rs1='f1', rs2='f2')
        self.check(0x5800f3d3, Opcode.FSQRT_S, rd='f7', rs1='f1')
        self.assertEqual(str(decode_instruction(0x0020f1d3)),
                         'fadd.s f3, f1, f2')

    def test_compare_writes_integer_register(self):
        instruction = self.check(0xa020a1d3, Opcode.FEQ_S,
                                 rd='x3', rs1='f1', rs2='f2')
        self.assertEqual(str(instruction), 'feq.s x3, f1, f2')

    def test_conversions_cross_register_files(self):
        self.check(0xc000f3d3, Opcode.FCVT_W_S, rd='x7', rs1='f1')
        self.check(0xd000f6d3, Opcode.FCVT_S_W, rd='f13', rs1='x1')
        self.check(0xe00084d3, Opcode.FMV_X_W, rd='x9', rs1='f1')
        self.check(0xf00080d3, Opcode.FMV_W_X, rd='f1', rs1='x1')
        self.check(0xe0009353, Opcode.FCLASS_S, rd='x6', rs1='f1')

    def test_fused_has_third_source(self):
        instruction = self.check(0x203170c3, Opcode.FMADD_S,
                                 rd='f1', rs1='f2', rs2='f3', rs3='f4')
        self.assertEqual(str(instruction), 'fmadd.s f1, f2, f3, f4')

    def test_loads_and_stores(self):
        self.check(0x008aa987, Opcode.FLW, rd='f19', rs1='x21', imm=8)
        self.check(0xff3aae27, Opcode.FSW, rs2='f19', rs1='x21', imm=-4)

    def test_csr_forms(self):
        self.check(0x00302573, Opcode.FRCSR, rd='x10')
        self.check(0x003615f3, Opcode.FSCSR, rd='x11', rs1='x12')
        self.check(0x0021d9f3, Opcode.FSRMI, rd='x19', imm=3)
        self.check(0x0012da73, Opcode.FSFLAGSI, rd='x20', imm=5)
        self.check(0x002026f3, Opcode.FRRM, rd='x13')
        self.check(0x00102873, Opcode.FRFLAGS, rd='x16')

    def test_unsupported_rounding_mode_is_rejected(self):
        with self.assertRaises(ValueError) as context:
            decode_instruction(0x002091d3)
        self.assertIn('floating-point', str(context.exception))


class TestFpRegisterFile(unittest.TestCase):

    def test_read_write_and_banking(self):
        register_file = FpRegisterFile(32, n_banks=4, read_ports=2,
                                       write_ports=1)
        self.assertTrue(register_file.request_write('f5', 0x3fc00000))
        self.assertEqual(register_file.request_read(['f5']), {'f5': 0x3fc00000})
        self.assertEqual(register_file['f5'], 0x3fc00000)
        self.assertTrue(register_file.request_write('f4', 1))
        self.assertEqual(register_file.n_read_accepted, 1)
        self.assertEqual(register_file.n_write_accepted, 2)


class TestFpReorderBuffer(unittest.TestCase):

    def test_fma_reads_three_same_bank_sources(self):
        clock = Clock()
        bus = BusLog()
        memory = SparseMemory()
        register_file = RegisterFile(32, 'x')
        fp_register_file = FpRegisterFile(32, n_banks=4, read_ports=3,
                                          write_ports=1)
        fp_register_file['f1'] = bits(1.5)
        fp_register_file['f5'] = bits(2.0)
        fp_register_file['f9'] = bits(1.0)
        unit = FpUnit(bus)
        station = ReservationStation()
        station.register(unit)
        load_store_queue = LoadStoreQueue(memory, bus)
        timing = PipelineTiming.from_config(load_config(None))
        rob = ReorderBuffer(register_file, station, load_store_queue,
                            vector_register_file=register_file,
                            fp_register_file=fp_register_file,
                            broadcast_bus=bus,
                            timing=timing)
        for component in (rob, station, load_store_queue, unit):
            clock.register(component)
        bus.subscribe(rob)
        bus.subscribe(station)
        bus.subscribe(load_store_queue)

        # f1, f5, and f9 all map to bank 1: the FMA needs three read ports.
        rob.feed(RiscvInstruction(Opcode.FMADD_S, 0, rd=4, rs1=1, rs2=5,
                                  rs3=9))
        for _ in range(100):
            clock.tick()
        self.assertEqual(fp_register_file['f4'], bits(4.0))
        self.assertEqual(fp_register_file.n_read_denied, 0)


class TestFloatProgram(unittest.TestCase):

    def test_program_computes_float_result_and_flags(self):
        source = '''
    .section .text
    .globl _start
_start:
    la t0, floats
    flw f1, 0(t0)
    flw f2, 4(t0)
    fadd.s f3, f1, f2
    fmadd.s f4, f1, f2, f3
    fsw f4, 8(t0)
    flw f5, 8(t0)
    fcvt.w.s a0, f5
    frflags a1
    frcsr a2
    add a3, a2, x0
    ebreak

    .section .data
    .align 2
floats:
    .word 0x3fc00000
    .word 0x40100000
    .word 0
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
        soc = SoC(program, load_config(None))
        try:
            completed = False
            for _ in range(2000):
                try:
                    soc.tick()
                except EndOfProgram:
                    completed = True
                    break
            self.assertTrue(completed, 'floating-point program deadlocked')
            self.assertEqual(soc.processor.register_file['x10'], 7)
            self.assertEqual(soc.processor.register_file['x11'], Fflag.NX)
            self.assertEqual(soc.processor.register_file['x13'], Fflag.NX)
            self.assertEqual(soc.processor.fp_register_file['f4'],
                             bits(7.125))
            self.assertEqual(memory.read(assembled.data_base + 8, 4),
                             bits(7.125))
            self.assertEqual(soc.processor.reorder_buffer.fp_state.fflags,
                             Fflag.NX)
        finally:
            soc.finalize()


if __name__ == '__main__':
    unittest.main()
