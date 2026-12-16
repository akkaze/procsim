"""The record Fetch hands to Decode for one instruction word."""

from typing import Optional

from procsim.branch.branch_info import BranchInfo
from procsim.isa.instruction import RiscvInstruction


class FetchedInstruction:
    """One fetched instruction word and everything known about it.

    ``instruction`` holds the form pre-decoded during fetch so that branch
    prediction can run. It stays ``None`` when only the raw word is available,
    in which case Decode decodes ``instruction_word`` itself.
    """

    pc: int
    instruction_word: int
    instruction: Optional[RiscvInstruction]
    branch_info: Optional[BranchInfo]

    def __init__(self, pc: int, instruction_word: int,
                 instruction: Optional[RiscvInstruction] = None,
                 branch_info: Optional[BranchInfo] = None) -> None:
        self.pc = pc
        self.instruction_word = instruction_word
        self.instruction = instruction
        self.branch_info = branch_info

    @property
    def instruction_str(self) -> str:
        """Readable form used by logs and reports."""
        if self.instruction is not None:
            return str(self.instruction)
        return '0x%08x' % self.instruction_word
