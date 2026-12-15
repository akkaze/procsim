from procsim.backend.instructions.memory.memory_access import MemoryAccess
from procsim.backend.result import Result
from procsim.isa.scalar import UINT32_MASK


class Load(MemoryAccess):
    """Load MemoryAccess Instruction.

    Args:
        tag: Tag to identify location inside ROB.
        address: Byte address in Memory to Load a value from.
        size: Access width in bytes.
        signed: True to sign-extend sub-word results.
    """

    is_write = False

    size: int
    signed: bool

    def __init__(self, tag, address, uid=None, spec_exec=None, imm=0,
                 size=4, signed=True):
        super().__init__(tag, address, uid, spec_exec, imm)
        self.size = size
        self.signed = signed

    def execute(self, memory):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        value = memory.read(self.address, self.size)
        if self.signed and self.size < 4:
            sign = 1 << (8 * self.size - 1)
            value = (value ^ sign) - sign
        return Result(self.tag, value & UINT32_MASK)
