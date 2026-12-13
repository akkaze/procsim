import unittest

from procsim.backend.instructions.scalar.branch import Branch
from procsim.backend.instructions.scalar.jump_register import JumpRegister
from procsim.backend.result import Result


class TestJumpRegister(unittest.TestCase):

    def test_receive_and_can_dispatch(self):
        ins = JumpRegister('ROB1', 'ROB2', 4)
        self.assertFalse(ins.can_dispatch())

        ins.receive(Result('ROB4', 0))
        self.assertFalse(ins.can_dispatch())

        ins.receive(Result('ROB2', 5))
        self.assertTrue(ins.can_dispatch())

        ins.receive(Result('ROB3', 0))
        self.assertTrue(ins.can_dispatch())

    def test_execute(self):
        ins = JumpRegister('ROB10', 'ROB4', 8)
        with self.assertRaises(ValueError):
            ins.execute()
        ins.receive(Result('ROB4', 7))
        self.assertEqual(ins.execute(), Result('ROB10', 14, Branch))
