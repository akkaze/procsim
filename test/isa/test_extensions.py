import unittest

from rv_asm import assemble_source

from procsim.config import load_config
from procsim.core.end_of_program import EndOfProgram
from procsim.cpu.processor import ProcessorOptions
from procsim.isa.decoder import decode_instruction
from procsim.isa.extensions import DEFAULT_ISA, Extension, IsaSpec
from procsim.isa.opcode import FP_INSTRUCTIONS, VECTOR_INSTRUCTIONS, Opcode
from procsim.memory.sparse import SparseMemory
from procsim.program import ElfProgram
from procsim.soc import SoC

FADD_WORD = 0x0020f1d3
MUL_WORD = 0x02d605b3
VADD_WORD = 0x023100d7

FP_SOURCE = '''
li x1, 0x3fc00000
fmv.w.x f1, x1
fadd.s f2, f1, f1
fcvt.w.s a0, f2
ebreak
'''


def build_soc(source, config, options=None):
    assembled = assemble_source(source)
    memory = SparseMemory()
    memory.write(assembled.text_base,
                 int.from_bytes(assembled.text, 'little'),
                 len(assembled.text))
    if assembled.data:
        memory.write(assembled.data_base,
                     int.from_bytes(assembled.data, 'little'),
                     len(assembled.data))
    program = ElfProgram(
        memory, assembled.entry, 0x7ffffff0,
        [(assembled.text_base, assembled.text_base + len(assembled.text))])
    return SoC(program, config, options)


def run_program(test, config, source, limit=2000):
    soc = build_soc(source, config)
    try:
        for _ in range(limit):
            try:
                soc.tick()
            except EndOfProgram:
                return soc
        test.fail('program did not halt within %d ticks' % limit)
    finally:
        soc.finalize()


class TestIsaSpec(unittest.TestCase):

    def test_canonical_forms(self):
        self.assertEqual(str(IsaSpec('rv32imfv')), 'rv32imfv')
        self.assertEqual(str(IsaSpec('RV32I_M_F')), 'rv32imf')
        self.assertEqual(str(IsaSpec('im')), 'rv32im')
        self.assertEqual(IsaSpec('rv32imf'), IsaSpec('rv32imf'))
        self.assertNotEqual(IsaSpec('rv32imf'), IsaSpec('rv32imfv'))
        self.assertTrue(IsaSpec('rv32imf').enabled(Extension.F))
        self.assertFalse(IsaSpec('rv32im').enabled(Extension.F))

    def test_invalid_specs(self):
        for spec in ('rv32imx', 'rv32mf', 'rv64imf', 'rv32imfdc'):
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    IsaSpec(spec)
        with self.assertRaises(TypeError):
            IsaSpec(32)

    def test_required_extension_mapping(self):
        self.assertEqual(DEFAULT_ISA.required(Opcode.MUL), Extension.M)
        self.assertEqual(DEFAULT_ISA.required(Opcode.FADD_S), Extension.F)
        self.assertEqual(DEFAULT_ISA.required(Opcode.VADD_VV), Extension.V)
        self.assertEqual(DEFAULT_ISA.required(Opcode.ADD), Extension.I)

    def test_default_isa_supports_every_implemented_group(self):
        for opcode in FP_INSTRUCTIONS | VECTOR_INSTRUCTIONS:
            with self.subTest(opcode=opcode):
                self.assertTrue(DEFAULT_ISA.supports(opcode))


class TestExtensionGating(unittest.TestCase):

    def test_disabled_group_is_rejected(self):
        with self.assertRaises(ValueError) as context:
            decode_instruction(FADD_WORD, isa=IsaSpec('rv32im'))
        self.assertIn('F extension', str(context.exception))
        with self.assertRaises(ValueError) as context:
            decode_instruction(MUL_WORD, isa=IsaSpec('rv32ifv'))
        self.assertIn('M extension', str(context.exception))
        with self.assertRaises(ValueError) as context:
            decode_instruction(VADD_WORD, isa=IsaSpec('rv32imf'))
        self.assertIn('V extension', str(context.exception))

    def test_enabled_group_decodes(self):
        self.assertEqual(decode_instruction(FADD_WORD, isa=IsaSpec('rv32imf')).op,
                         Opcode.FADD_S)
        self.assertEqual(decode_instruction(MUL_WORD, isa=IsaSpec('rv32im')).op,
                         Opcode.MUL)
        self.assertEqual(
            decode_instruction(VADD_WORD, isa=IsaSpec('rv32imfv')).op,
            Opcode.VADD_VV)

    def test_default_decode_is_permissive(self):
        self.assertEqual(decode_instruction(FADD_WORD).op, Opcode.FADD_S)


class TestConfiguredIsa(unittest.TestCase):

    def test_default_config_enables_all_implemented_groups(self):
        self.assertEqual(load_config(None)['cpu']['isa'], 'rv32imfv')

    def test_fp_program_is_rejected_without_f(self):
        config = load_config(None)
        config['cpu']['isa'] = 'rv32im'
        soc = build_soc(FP_SOURCE, config)
        try:
            with self.assertRaises(ValueError) as context:
                for _ in range(200):
                    soc.tick()
            self.assertIn('F extension', str(context.exception))
            self.assertEqual(str(soc.processor.isa), 'rv32im')
        finally:
            soc.finalize()

    def test_integer_program_runs_without_extra_groups(self):
        config = load_config(None)
        config['cpu']['isa'] = 'rv32im'
        soc = run_program(self, config, 'li a0, 5\nebreak\n')
        self.assertEqual(soc.processor.register_file['x10'], 5)
        self.assertEqual(str(soc.processor.isa), 'rv32im')

    def test_runtime_override_reenables_f(self):
        config = load_config(None)
        config['cpu']['isa'] = 'rv32im'
        soc = build_soc(FP_SOURCE, config,
                        options=ProcessorOptions(isa='rv32imfv'))
        try:
            for _ in range(500):
                try:
                    soc.tick()
                except EndOfProgram:
                    break
            else:
                self.fail('overridden FP program did not halt')
            self.assertEqual(soc.processor.register_file['x10'], 3)
            self.assertEqual(str(soc.processor.isa), 'rv32imfv')
        finally:
            soc.finalize()


if __name__ == '__main__':
    unittest.main()
