from typing import Any

from procsim.backend.instructions.instruction import Instruction
from procsim.backend.result import Result
from procsim.isa.opcode import VECTOR_MOVES
from procsim.isa.scalar import UINT32_MASK
from procsim.isa.vector import VLMAX, VECTOR_ALU_OPERATIONS, VectorValue


class VectorInteger(Instruction):
    """RV32V integer operation on e32 elements with LMUL=1."""

    tag: Any
    operation: Any
    vector: Any
    operand: Any
    vlmax: int
    vl: int

    def __init__(self, tag, operation, vector, operand, vl, vlmax=VLMAX):
        super().__init__()
        # Fallback; overridden by PipelineTiming.vector_latency from pipeline.yaml.
        self.DELAY = 3
        self.tag = tag
        self.operation = operation
        self.vector = vector
        self.operand = operand
        self.vlmax = vlmax
        self.vl = vl

    def receive(self, result):
        if self.vector == result.tag:
            self.vector = result.value
        if self.operand == result.tag:
            self.operand = result.value

    def can_dispatch(self):
        vector_ready = self.vector is None or not isinstance(self.vector, str)
        return vector_ready and not isinstance(self.operand, str)

    def execute(self):
        if not self.can_dispatch():
            raise ValueError('unable to execute: operand(s) not available')
        result = [0] * self.vlmax
        if self.operation in VECTOR_MOVES:
            value = self.operand & UINT32_MASK
            for index in range(self.vl):
                result[index] = value
            return Result(self.tag, VectorValue(result))

        operation = VECTOR_ALU_OPERATIONS[self.operation]
        for index in range(self.vl):
            left = self.vector[index]
            right = (self.operand[index]
                     if isinstance(self.operand, VectorValue)
                     else self.operand)
            result[index] = operation(left, right) & UINT32_MASK
        return Result(self.tag, VectorValue(result))
