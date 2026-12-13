from procsim.backend.instructions.memory.memory_access import MemoryAccess
from procsim.backend.instructions.vector.vector import Vector
from procsim.backend.result import Result
from procsim.isa.scalar import UINT32_MASK
from procsim.isa.vector import VectorValue


class VectorLoad(MemoryAccess, Vector):
    """Unit-stride vle32.v load returning one 32-bit element per lane."""

    is_write = False

    def __init__(self, tag, address, uid=None, spec_exec=None, imm=0, vl=0):
        super().__init__(tag, address, uid, spec_exec, imm)
        Vector.__init__(self, vl)

    def execute(self, memory):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        values = VectorValue(
            memory.read((self.address + 4 * index) & UINT32_MASK, 4)
            for index in range(self.vl))
        return Result(self.tag, values)
