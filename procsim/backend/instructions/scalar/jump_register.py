from typing import Any

from procsim.backend.instructions.scalar.branch import Branch
from procsim.backend.result import Result
from procsim.isa.scalar import UINT32_MASK


class JumpRegister(Branch):
    """RV32 JALR target computation.

    The target is only known at execution time, so the ROB redirects the
    pipeline when this instruction commits.

    Args:
        tag: Tag to identify location inside ROB.
        operand: Value of the base register or its ROB tag.
        imm: Sign-extended byte offset.
    """

    tag: Any
    operand: Any
    imm: int

    def __init__(self, tag, operand, imm):
        super().__init__()
        # Fallback; overridden by PipelineTiming.jump_latency from pipeline.yaml.
        self.DELAY = 1
        self.tag = tag
        self.operand = operand
        self.imm = imm

    def receive(self, result):
        if self.operand == result.tag:
            self.operand = result.value

    def can_dispatch(self):
        return isinstance(self.operand, int)

    def execute(self):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand not available')
        target = (self.operand + self.imm) & ~1 & UINT32_MASK
        return Result(self.tag, target, typ=Branch)
