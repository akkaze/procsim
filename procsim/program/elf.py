from elftools.elf.elffile import ELFFile

from procsim.memory.sparse import ADDRESS_SPACE_BYTES, SparseMemory

PF_X = 1
SHF_EXECINSTR = 0x4


class ElfProgram:
    """Loadable RV32 executable image.

    Attributes:
        memory: SparseMemory containing every PT_LOAD segment.
        entry: Address of the first instruction to fetch.
        stack_pointer: Initial value of x2.
        text_ranges: (start, end) byte ranges of executable segment contents.
    """

    def __init__(self, memory, entry, stack_pointer, text_ranges):
        self.memory = memory
        self.entry = entry
        self.stack_pointer = stack_pointer
        self.text_ranges = text_ranges


def load_elf(path, stack_pointer=0x7ffffff0):
    """Load a statically linked RV32 ELF executable with pyelftools."""
    with open(path, 'rb') as elf_file:
        elf = ELFFile(elf_file)
        _validate(elf, path)
        memory = SparseMemory()
        text_ranges = []
        for segment in elf.iter_segments():
            if segment['p_type'] != 'PT_LOAD':
                continue
            address = segment['p_vaddr']
            filesz = segment['p_filesz']
            memsz = segment['p_memsz']
            if filesz > memsz:
                raise ValueError('PT_LOAD at 0x%x has filesz larger than memsz'
                                 % address)
            if address + memsz > ADDRESS_SPACE_BYTES:
                raise ValueError('PT_LOAD at 0x%x exceeds the 32-bit address space'
                                 % address)
            data = segment.data() if filesz else b''
            for offset, byte in enumerate(data):
                memory[address + offset] = byte
            if segment['p_flags'] & PF_X and filesz:
                text_ranges.append((address, address + filesz))
        entry = elf.header['e_entry']
        executable_sections = [
            (section['sh_addr'], section['sh_addr'] + section['sh_size'])
            for section in elf.iter_sections()
            if (section['sh_flags'] & SHF_EXECINSTR
                and section['sh_type'] == 'SHT_PROGBITS'
                and section['sh_size'])]
        if executable_sections:
            text_ranges = executable_sections

    if not text_ranges:
        raise ValueError('executable has no executable PT_LOAD contents')
    if entry % 4 != 0:
        raise ValueError('entry address 0x%x is not 4-byte aligned' % entry)
    if not any(start <= entry < end for start, end in text_ranges):
        raise ValueError('entry address 0x%x is not in an executable segment'
                         % entry)
    return ElfProgram(memory, entry, stack_pointer, text_ranges)


def _validate(elf, path):
    if elf.elfclass != 32:
        raise ValueError('%s is not an ELF32 executable' % path)
    if not elf.little_endian:
        raise ValueError('%s is not little-endian' % path)
    if elf.header['e_type'] != 'ET_EXEC':
        raise ValueError('%s is not an ET_EXEC executable' % path)
    if elf.header['e_machine'] != 'EM_RISCV':
        raise ValueError('%s is not a RISC-V executable' % path)
    if elf.header['e_version'] != 'EV_CURRENT':
        raise ValueError('%s has an unsupported ELF version' % path)
