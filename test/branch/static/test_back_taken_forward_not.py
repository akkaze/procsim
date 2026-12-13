import random
import unittest

from procsim.branch.branch_info import BranchInfo
from procsim.branch.static.back_taken_forward_not import BackTakenForwardNot
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode


def branch(pc, imm):
    return RiscvInstruction(Opcode.BEQ, pc, rs1=1, rs2=2, imm=imm)


class TestBackTakenForwardNot(unittest.TestCase):

    def test_back_taken_forward_not(self):
        predictor = BackTakenForwardNot()

        for _ in range(100):
            pc = random.randint(1, 1000)
            imm = random.randint(1, 1000)
            self.assertEqual(predictor.predict(branch(pc, imm)),
                             BranchInfo(imm < 0, pc + imm, pc + 4, pc))
