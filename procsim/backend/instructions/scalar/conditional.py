from typing import Any

from procsim.backend.instructions.scalar.branch import Branch
from procsim.backend.result import Result
from procsim.isa.scalar import BRANCH_OPERATIONS


class Conditional(Branch):
    """RV32 conditional branch instruction.

    Args:
        tag: Tag to identify location inside ROB.
        operation: Branch condition name from BRANCH_OPERATIONS.
        operand_1, operand_2: Operands for the condition.
    """

    tag: Any
    operation: Any
    operand_1: Any
    operand_2: Any

    def __init__(self, tag, operation, operand_1, operand_2):
        super().__init__()
        # Fallback; overridden by PipelineTiming.branch_latency from pipeline.yaml.
        self.DELAY = 2
        self.tag = tag
        self.operation = operation
        self.operand_1 = operand_1
        self.operand_2 = operand_2

    def receive(self, result):
        if self.operand_1 == result.tag:
            self.operand_1 = result.value
        if self.operand_2 == result.tag:
            self.operand_2 = result.value

    def can_dispatch(self):
        return (isinstance(self.operand_1, int)
                and isinstance(self.operand_2, int))

    def execute(self):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        value = BRANCH_OPERATIONS[self.operation](self.operand_1, self.operand_2)
        return Result(self.tag, value, typ=Branch)
