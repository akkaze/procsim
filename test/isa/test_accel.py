import struct
import unittest
from pathlib import Path

from rv_asm import assemble_source

from procsim.isa import accel
from procsim.isa.decoder import _decode_python

PROGRAMS = Path(__file__).resolve().parents[2] / 'programs'
ERROR_WORDS = (
    0x00000000,  # Compressed.
    0x0000007f,  # Unknown opcode.
    0x00001067,  # jalr with funct3 != 0.
    0x00006007,  # Masked vector load.
    0x08006007,  # Unsupported vector load encoding.
    0x00006027,  # Masked vector store.
    0x08006027,  # Unsupported vector store encoding.
    0x00000057,  # Masked vector ALU.
    0x06000057,  # Unsupported vector ALU.
    0x002091d3,  # fadd.s with an unsupported rounding mode.
)


def program_words():
    words = []
    for path in sorted(PROGRAMS.glob('*.S')):
        program = assemble_source(path.read_text())
        count = len(program.text) // 4
        words.extend(struct.unpack('<%dI' % count, program.text))
    return words


@unittest.skipUnless(accel.available, 'Rust accelerator is not built')
class TestRustDecoder(unittest.TestCase):

    def assert_same(self, word, pc=0):
        try:
            expected = _decode_python(word, pc)
        except ValueError as error:
            with self.assertRaises(ValueError) as context:
                accel.decode(word, pc)
            self.assertEqual(str(context.exception), str(error))
            return
        actual = accel.decode(word, pc)
        for field in ('op', 'pc', 'rd', 'rs1', 'rs2', 'rs3', 'imm', 'vtype',
                      'raw'):
            self.assertEqual(getattr(actual, field),
                             getattr(expected, field),
                             '%s differs for 0x%08x' % (field, word))

    def test_matches_python_for_example_programs(self):
        words = program_words()
        self.assertTrue(words)
        for word in words:
            with self.subTest(word='0x%08x' % word):
                self.assert_same(word)

    def test_matches_python_for_error_words(self):
        for word in ERROR_WORDS:
            with self.subTest(word='0x%08x' % word):
                self.assert_same(word)

    def test_matches_python_for_machine_code_encodings(self):
        words = [
            0x00500093,  # addi x1, x0, 5
            0x008000ef,  # jal x1, 8
            0x00208463,  # beq x1, x2, 8
            0x00532423,  # sw x5, 8(x6)
            0x00832283,  # lw x5, 8(x6)
            0x023100b3,  # mul x1, x2, x3
            0x000302b7,  # lui x5, 0x30
            0x800002b7,  # lui x5, 0x80000
            0x00007057,  # vsetvli x0, x0, e32,m1
            0x0020f1d3,  # fadd.s f3, f1, f2
            0x5800f3d3,  # fsqrt.s f7, f1
            0xc000f3d3,  # fcvt.w.s x7, f1
            0x008aa987,  # flw f19, 8(x21)
            0xff3aae27,  # fsw f19, -4(x21)
            0x203170c3,  # fmadd.s f1, f2, f3, f4
            0x00302573,  # frcsr x10
            0x0012da73,  # fsflagsi x20, 5
        ]
        for word in words:
            with self.subTest(word='0x%08x' % word):
                self.assert_same(word, pc=0x11000)
