import unittest

from procsim.backend.units.branch_unit import BranchUnit
from procsim.backend.instructions.scalar.branch import Branch
from procsim.backend.instructions.scalar.conditional import Conditional
from procsim.backend.instructions.scalar.jump_register import JumpRegister
from procsim.isa.opcode import Opcode
from procsim.backend.result import Result
from test.backend.bus_log import BusLog


class TestBranchUnit(unittest.TestCase):

    def setUp(self):
        self.bus_log = BusLog()

    def test_correct_result(self):
        """Test correct Result computed by BranchUnit and published."""
        tests = []

        cond = Conditional('ROB1', Opcode.BLT, 5, 6)
        cond.DELAY = 1
        tests.append((cond, Result('ROB1', True, typ=Branch)))

        cond = Conditional('ROB1', Opcode.BLT, 6, 6)
        cond.DELAY = 1
        tests.append((cond, Result('ROB1', False, typ=Branch)))

        jump = JumpRegister('ROB2', 8, 2)
        jump.DELAY = 1
        tests.append((jump, Result('ROB2', 10, typ=Branch)))

        for ins, exp_result in tests:
            self.bus_log.reset()
            unit = BranchUnit(self.bus_log)
            unit.feed(ins)
            unit.trigger()
            unit.tick()
            self.assertListEqual(self.bus_log.log, [exp_result])

    def test_full(self):
        """Test BranchUnit full method updates correctly after ticks."""
        cond = Conditional('ROB1', Opcode.BLT, 11, 13)
        cond.DELAY = 5

        jump = JumpRegister('ROB1', 8, 2)
        jump.DELAY = 10

        for ins in [cond, jump]:
            unit = BranchUnit(self.bus_log)
            self.assertFalse(unit.full(),
                             'BranchUnit should not be full after initialization')
            unit.feed(ins)
            self.assertTrue(unit.full(),
                            'BranchUnit should be full after being fed')
            unit.trigger()
            for _ in range(ins.DELAY - 1):
                unit.tick()
                self.assertTrue(unit.full(),
                                'BranchUnit should be full before DELAY ticks')
            unit.tick()
            self.assertFalse(unit.full(),
                             'BranchUnit should not be full after DELAY ticks')

    def test_capability(self):
        unit = BranchUnit(self.bus_log)
        self.assertEqual(unit.capability(), Branch)

    def test_flush(self):
        """Ensure flush flushes the BranchUnit."""
        unit = BranchUnit(self.bus_log)
        unit.feed(JumpRegister('ROB1', 8, 2))
        self.assertTrue(unit.full(),
                        'BranchUnit should be full after being fed')
        unit.flush()
        self.assertFalse(unit.full(),
                         'BranchUnit should not be full after flush')
