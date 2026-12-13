import random
import unittest

from procsim.branch.branch_info import BranchInfo
from procsim.branch.static.never_taken import NeverTaken
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode


def branch(pc, imm):
    return RiscvInstruction(Opcode.BEQ, pc, rs1=1, rs2=2, imm=imm)


class TestNeverTaken(unittest.TestCase):

    def test_never_taken(self):
        predictor = NeverTaken()

        for _ in range(100):
            pc = random.randint(1, 1000)
            imm = random.randint(1, 1000)
            self.assertEqual(predictor.predict(branch(pc, imm)),
                             BranchInfo(False, pc + imm, pc + 4, pc))
