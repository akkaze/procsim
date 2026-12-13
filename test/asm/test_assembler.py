import struct
import tempfile
import unittest
from pathlib import Path

from rv_asm import assemble_file, assemble_source
from rv_asm.elf import ELF_HEADER, verify_elf
from procsim.program import load_elf

PROGRAMS = Path(__file__).resolve().parents[2] / 'programs'


def words(program):
    return list(struct.unpack('<%dI' % (len(program.text) // 4),
                              program.text))


class TestAssembler(unittest.TestCase):

    def test_known_encodings(self):
        source = """
            .section .text
        _start:
            addi x1, x0, 5
            sw x1, 4(x2)
            beq x1, x2, target
            addi x0, x0, 0
        target:
            ebreak
        """
        program = assemble_source(source)
        self.assertEqual(words(program), [
            0x00500093,
            0x00112223,
            0x00208463,
            0x00000013,
            0x00100073,
        ])

    def test_li_and_la(self):
        source = """
            .section .text
        _start:
            li x1, 5
            li x2, 0x20000
            la x3, value
            ebreak
            .data
            .align 2
        value:
            .word 0x12345678
        """
        program = assemble_source(source)
        self.assertEqual(words(program), [
            0x00500093,
            0x00020137,
            0x00010113,
            0x000201b7,
            0x00018193,
            0x00100073,
        ])
        self.assertEqual(program.labels['value'], 0x20000)
        self.assertEqual(struct.unpack('<I', program.data)[0], 0x12345678)
        self.assertEqual(program.entry, 0x11000)

    def test_pseudo_branch_and_jump(self):
        source = """
            .section .text
        _start:
            bnez x1, done
            j done
            addi x0, x0, 0
        done:
            ebreak
        """
        program = assemble_source(source)
        self.assertEqual(words(program), [
            0x00009663,
            0x0080006f,
            0x00000013,
            0x00100073,
        ])

    def test_elf_roundtrip(self):
        source = """
            .section .text
        _start:
            li x1, 7
            ebreak
            .data
            .align 2
        result:
            .word 42
        """
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'program.elf'
            assemble_file_from_source(source, output)
            program = load_elf(output)
        self.assertEqual(program.entry, 0x11000)
        self.assertEqual(program.stack_pointer, 0x7ffffff0)
        self.assertEqual(program.memory.read(0x11000, 4), 0x00700093)
        self.assertEqual(program.memory.read(0x20000, 4), 42)
        self.assertEqual(program.text_ranges, [(0x11000, 0x11008)])

    def test_elf_verification_rejects_bad_segment_address(self):
        source = """
            .section .text
        _start:
            ebreak
        """
        program = assemble_source(source)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'program.elf'
            assemble_file_from_source(source, output)
            with output.open('r+b') as elf_file:
                elf_file.seek(ELF_HEADER.size + 8)
                elf_file.write(struct.pack('<I', program.text_base + 4))
            with self.assertRaisesRegex(ValueError, 'p_vaddr'):
                verify_elf(output, program)

    def test_rars_pseudos_and_string_directives(self):
        source = '''
            .data
        msg:
            .asciz "hi # there"
            .text
        _start:
            li x1, 5
            beqz x0, done
            sext.b x2, x1
            call done
        done:
            ebreak
        '''
        program = assemble_source(source)
        self.assertEqual(program.data, b'hi # there\x00')
        self.assertEqual(program.labels['msg'], 0x20000)
        self.assertEqual(words(program)[1], 0x00000a63)

    def test_all_example_programs_assemble(self):
        for path in sorted(PROGRAMS.glob('*.S')):
            with self.subTest(program=path.name):
                program = assemble_source(path.read_text())
                self.assertGreater(len(program.text), 0)
                self.assertEqual(program.entry, 0x11000)
                self.assertEqual(len(program.text) % 4, 0)


def assemble_file_from_source(source, output):
    with tempfile.NamedTemporaryFile('w', suffix='.S', delete=False) as file:
        file.write(source)
        path = Path(file.name)
    try:
        return assemble_file(path, output)
    finally:
        path.unlink()
