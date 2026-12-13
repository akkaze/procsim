import unittest

from rv_asm import assemble_source

from procsim.config import load_config
from procsim.core.end_of_program import EndOfProgram
from procsim.cpu.processor import ProcessorOptions
from procsim.isa.decoder import decode_instruction
from procsim.isa.isa_parser import DEFAULT_ISA, Extension, IsaParser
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


class TestIsaParser(unittest.TestCase):

    def test_canonical_forms(self):
        self.assertEqual(IsaParser.parse('rv32imfv').isa_string, 'rv32imfv')
        self.assertEqual(IsaParser.parse('RV32I_M_F').isa_string, 'rv32imf')
        self.assertEqual(IsaParser.parse('im').isa_string, 'rv32im')
        self.assertEqual(IsaParser.parse('rv32imf').isa_string,
                         IsaParser.parse('rv32imf').isa_string)
        self.assertNotEqual(IsaParser.parse('rv32imf').isa_string,
                            IsaParser.parse('rv32imfv').isa_string)
        self.assertTrue(IsaParser.parse('rv32imf').has(Extension.F))
        self.assertFalse(IsaParser.parse('rv32im').has(Extension.F))

    def test_invalid_specs(self):
        for spec in ('rv32imx', 'rv32mf', 'rv64imf', 'rv32imfdc'):
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    IsaParser.parse(spec)

    def test_implied_extensions(self):
        # F implies Zicsr.
        isa = IsaParser.parse('rv32imf')
        self.assertTrue(isa.has(Extension.ZICSR))
        # V implies Zve32x and Zvl128b.
        isa = IsaParser.parse('rv32imfv')
        self.assertTrue(isa.has(Extension.ZVE32X))
        self.assertTrue(isa.has(Extension.ZVL128B))
        self.assertEqual(isa.vlen, 128)
        self.assertEqual(isa.elen, 32)

    def test_vector_parameters_from_isa_string(self):
        isa = IsaParser.parse('rv32imf_zve32x_zvl64b')
        self.assertEqual(isa.vlen, 64)
        self.assertEqual(isa.elen, 32)
        self.assertTrue(isa.has(Extension.ZVE32X))
        self.assertFalse(isa.has(Extension.V))

    def test_canonical_order_enforced(self):
        with self.assertRaises(ValueError):
            IsaParser.parse('rv32ifm')

    def test_default_isa_supports_every_implemented_group(self):
        isa = IsaParser.parse(DEFAULT_ISA)
        for opcode in FP_INSTRUCTIONS | VECTOR_INSTRUCTIONS:
            with self.subTest(opcode=opcode):
                isa.check(opcode)  # must not raise


class TestExtensionGating(unittest.TestCase):

    def test_disabled_group_is_rejected(self):
        with self.assertRaises(ValueError):
            decode_instruction(FADD_WORD, isa=IsaParser.parse('rv32im'))
        with self.assertRaises(ValueError):
            decode_instruction(MUL_WORD, isa=IsaParser.parse('rv32ifv'))
        with self.assertRaises(ValueError):
            decode_instruction(VADD_WORD, isa=IsaParser.parse('rv32imf'))

    def test_enabled_group_decodes(self):
        self.assertEqual(decode_instruction(FADD_WORD,
                                            isa=IsaParser.parse('rv32imf')).op,
                         Opcode.FADD_S)
        self.assertEqual(decode_instruction(MUL_WORD,
                                            isa=IsaParser.parse('rv32im')).op,
                         Opcode.MUL)
        self.assertEqual(
            decode_instruction(VADD_WORD,
                               isa=IsaParser.parse('rv32imfv')).op,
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
            with self.assertRaises(ValueError):
                for _ in range(200):
                    soc.tick()
            self.assertEqual(soc.processor.isa.isa_string, 'rv32im')
        finally:
            soc.finalize()

    def test_integer_program_runs_without_extra_groups(self):
        config = load_config(None)
        config['cpu']['isa'] = 'rv32im'
        soc = run_program(self, config, 'li a0, 5\nebreak\n')
        self.assertEqual(soc.processor.register_file['x10'], 5)
        self.assertEqual(soc.processor.isa.isa_string, 'rv32im')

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
            self.assertEqual(soc.processor.isa.isa_string, 'rv32imfv')
        finally:
            soc.finalize()


if __name__ == '__main__':
    unittest.main()
