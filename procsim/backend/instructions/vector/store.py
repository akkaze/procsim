from procsim.backend.instructions.memory.store import Store
from procsim.backend.instructions.vector.vector import Vector
from procsim.isa.scalar import UINT32_MASK


class VectorStore(Store, Vector):
    """Unit-stride vse32.v store consuming one 32-bit element per lane."""

    def __init__(self, tag, address, value, uid=None, spec_exec=None, imm=0,
                 vl=0):
        super().__init__(tag, address, value, uid, spec_exec, imm, size=4)
        Vector.__init__(self, vl)

    def can_dispatch(self):
        return (isinstance(self.base, int)
                and not isinstance(self.value, str))

    def execute(self, memory):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        for index in range(self.vl):
            memory.write((self.address + 4 * index) & UINT32_MASK,
                         self.value[index], 4)
