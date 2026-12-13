from procsim.backend.instructions.instruction import Instruction
from procsim.backend.result import Result
from procsim.isa.fp import FP_OPERATIONS
from procsim.isa.opcode import Opcode

FP_DELAYS = {
    Opcode.FDIV_S: 10,
    Opcode.FSQRT_S: 14,
}
DEFAULT_FP_DELAY = 4


class Floating(Instruction):
    """RV32F single-precision operation executed by an FpUnit.

    Operands are 32-bit bit patterns or ROB tags. Unused source positions stay
    ``None`` so that unary and fused operations share one instruction class.
    """

    def __init__(self, tag, operation, operand_1=None, operand_2=None,
                 operand_3=None):
        super().__init__()
        self.DELAY = FP_DELAYS.get(operation, DEFAULT_FP_DELAY)
        self.tag = tag
        self.operation = operation
        self.operand_1 = operand_1
        self.operand_2 = operand_2
        self.operand_3 = operand_3

    def receive(self, result):
        if self.operand_1 == result.tag:
            self.operand_1 = result.value
        if self.operand_2 == result.tag:
            self.operand_2 = result.value
        if self.operand_3 == result.tag:
            self.operand_3 = result.value

    def can_dispatch(self):
        return all(operand is None or isinstance(operand, int)
                   for operand in (self.operand_1, self.operand_2,
                                   self.operand_3))

    def execute(self):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        operation = FP_OPERATIONS[self.operation]
        value, flags = operation(self.operand_1, self.operand_2,
                                 self.operand_3)
        return Result(self.tag, value, flags=int(flags))
