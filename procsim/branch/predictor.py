import abc

from procsim.branch.branch_info import BranchInfo
from procsim.isa.scalar import UINT32_MASK


class Predictor(abc.ABC):
    """A Predictor predicts the result of a conditional branch instruction."""

    def __init__(self) -> None:
        # Keep subclasses' super().__init__() within the native class hierarchy.
        pass

    @abc.abstractmethod
    def predict(self, instruction):
        """Return BranchInfo for the conditional branch instruction."""
        pass

    @abc.abstractmethod
    def receive(self, addr, taken):
        """Receive information whether the branch at addr was taken or not."""
        pass

    def _branch_info(self, instruction, taken):
        return BranchInfo(taken,
                          (instruction.pc + instruction.imm) & UINT32_MASK,
                          (instruction.pc + 4) & UINT32_MASK,
                          instruction.pc)
