import abc
from typing import Any

from procsim.backend.instructions.instruction import Instruction
from procsim.isa.scalar import UINT32_MASK


class MemoryAccess(Instruction):
    """MemoryAccess Instructions that Store or Load a value.

    Args:
        tag: Tag to identify location inside ROB.
        base: Base address or the ROB tag that will produce it.
        uid: Unique ID used to link Instructions across units.
        spec_exec: True if the Instruction is speculatively executed.
        imm: Byte offset added to the base address.
    """

    tag: Any
    base: Any
    imm: int
    burst_type: str
    uid: Any
    spec_exec: Any
    forwarded: bool
    memory_pending: bool

    def __init__(self, tag, base, uid=None, spec_exec=None, imm=0) -> None:
        super().__init__()
        # Fallback; overridden by PipelineTiming.load_store_latency from pipeline.yaml.
        self.DELAY = 4
        self.tag = tag
        self.base = base
        self.imm = imm
        self.burst_type = 'INCR'
        self.uid = uid
        self.spec_exec = spec_exec
        self.forwarded = False
        self.memory_pending = False

    @property
    def address(self) -> int | None:
        """Return the byte address, or None while the base is unresolved."""
        if isinstance(self.base, int):
            return (self.base + self.imm) & UINT32_MASK
        return None

    @address.setter
    def address(self, address: int) -> None:
        self.base = address
        self.imm = 0

    def receive(self, result):
        if self.base == result.tag:
            self.base = result.value

    def can_dispatch(self):
        return isinstance(self.base, int)
