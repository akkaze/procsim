from typing import Any

from procsim.backend.instructions.memory.memory_access import MemoryAccess


class Store(MemoryAccess):
    """Store MemoryAccess Instruction.

    Args:
        tag: Tag to identify location inside ROB.
        address: Byte address in Memory to Store value to.
        value: Value to Store to Memory.
        size: Access width in bytes.
    """

    is_write = True

    value: Any
    size: int

    def __init__(self, tag, address, value, uid=None, spec_exec=None, imm=0,
                 size=4) -> None:
        super().__init__(tag, address, uid, spec_exec, imm)
        self.value = value
        self.size = size

    def receive(self, result):
        super().receive(result)
        if self.value == result.tag:
            self.value = result.value

    def can_dispatch(self):
        return isinstance(self.address, int) and isinstance(self.value, int)

    def execute(self, memory):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        memory.write(self.address, self.value, self.size)
