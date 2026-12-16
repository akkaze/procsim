import unittest

from procsim.branch.branch_info import BranchInfo
from procsim.branch.dynamic.gshare import GShare
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode


def branch(pc, imm=100):
    return RiscvInstruction(Opcode.BEQ, pc, rs1=1, rs2=2, imm=imm)


class TestGShare(unittest.TestCase):

    def test_initial_prediction_is_weakly_taken(self):
        """A fresh gshare table predicts taken while counters are weak."""
        gshare = GShare(n_entries=64, n_prediction_bits=2, history_bits=4)
        self.assertEqual(gshare.predict(branch(0)),
                         BranchInfo(True, 100, 4, 0))
        self.assertEqual(gshare.history, 0)

    def test_saturating_counter(self):
        """The counter saturates instead of wrapping."""
        gshare = GShare(n_entries=1, n_prediction_bits=2, history_bits=2)
        for _ in range(10):
            gshare.receive(0, False)
        self.assertFalse(gshare.predict(branch(0)).taken)
        for _ in range(2):
            gshare.receive(0, True)
        self.assertTrue(gshare.predict(branch(0)).taken)

    def test_history_changes_the_indexed_counter(self):
        """The same PC indexes a different counter after history shifts."""
        gshare = GShare(n_entries=4, n_prediction_bits=2, history_bits=2)
        for _ in range(4):
            gshare.receive(0, False)
        self.assertFalse(gshare.predict(branch(0)).taken)

        # A different branch resolves taken with no history yet, so it only
        # shifts the global history register.
        gshare.receive(4, True)
        self.assertEqual(gshare.history, 1)
        self.assertTrue(gshare.predict(branch(0)).taken)

    def test_history_is_masked_to_configured_width(self):
        gshare = GShare(n_entries=8, n_prediction_bits=2, history_bits=3)
        for address in range(16):
            gshare.receive(address, True)
        self.assertEqual(gshare.history, 0b111)

    def test_invalid_parameters(self):
        for n_entries, bits, history in ((0, 2, 2), (4, 0, 2), (4, 2, 0)):
            with self.subTest(n_entries=n_entries, bits=bits,
                              history=history):
                with self.assertRaises(ValueError):
                    GShare(n_entries, bits, history)


if __name__ == '__main__':
    unittest.main()
