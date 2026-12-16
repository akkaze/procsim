import unittest

from procsim.backend.instructions.scalar.integer_logical import IntegerLogical
from procsim.isa.opcode import Opcode
from procsim.backend.units.integer_unit import IntegerUnit
from procsim.backend.result import Result
from test.backend.bus_log import BusLog

class TestIntegerUnit(unittest.TestCase):

    def setUp(self):
        self.bus_log = BusLog()

    def test_correct_result(self):
        """Test correct Result computed by IntegerUnit and published."""
        add = IntegerLogical('ROB1', Opcode.ADD, 5, 6)
        add.DELAY = 1

        unit = IntegerUnit(self.bus_log)
        unit.feed(add)
        unit.trigger()
        unit.tick()
        self.assertEqual(self.bus_log.log, [Result('ROB1', 11)])

    def test_full(self):
        """A pipelined unit is full only within the cycle it was fed."""
        add = IntegerLogical('ROB1', Opcode.ADD, 11, 13)
        add.DELAY = 5
        unit = IntegerUnit(self.bus_log)
        self.assertFalse(unit.full(),
                         'IntegerUnit should not be full after initialization')
        unit.feed(add)
        self.assertTrue(unit.full(),
                        'IntegerUnit should be full in the cycle it was fed')
        unit.trigger()
        self.assertFalse(unit.full(),
                         'A pipelined IntegerUnit accepts a new instruction next cycle')

    def test_latency_preserved(self):
        """Results are published exactly DELAY cycles after feed."""
        unit = IntegerUnit(self.bus_log)
        add = IntegerLogical('ROB1', Opcode.ADD, 3, 4)
        add.DELAY = 5
        unit.feed(add)
        unit.trigger()
        for _ in range(4):
            unit.tick()
            self.assertEqual(self.bus_log.log, [])
        unit.tick()
        self.assertEqual(self.bus_log.log, [Result('ROB1', 7)])

    def test_stage_advances(self):
        """The stage property tracks which pipeline stage an entry occupies."""
        unit = IntegerUnit(self.bus_log)
        add = IntegerLogical('ROB1', Opcode.ADD, 1, 2)
        add.DELAY = 3
        unit.feed(add)
        entry = unit.future[0]
        self.assertEqual(entry.stage, 1)
        unit.trigger()  # join current after the feed cycle
        self.assertEqual(entry.stage, 1)
        unit.trigger()  # remaining 2 -> 1
        self.assertEqual(entry.stage, 2)
        unit.trigger()  # remaining 1 -> 0, final stage
        self.assertEqual(entry.stage, 3)

    def test_pipelined_throughput(self):
        """One instruction can be fed per cycle once the pipeline is full."""
        unit = IntegerUnit(self.bus_log)
        for i in range(4):
            ins = IntegerLogical('ROB%d' % i, Opcode.ADD, i, 1)
            ins.DELAY = 2
            self.assertFalse(unit.full())
            unit.feed(ins)
            unit.tick()
        for _ in range(2):
            unit.tick()
        self.assertEqual([r.tag for r in self.bus_log.log],
                         ['ROB0', 'ROB1', 'ROB2', 'ROB3'])
        self.assertEqual([r.value for r in self.bus_log.log],
                         [1, 2, 3, 4])

    def test_capability(self):
        unit = IntegerUnit(self.bus_log)
        self.assertEqual(unit.capability(), IntegerLogical)

    def test_flush(self):
        """Ensure flush flushes the IntegerUnit."""
        unit = IntegerUnit(self.bus_log)
        unit.feed(IntegerLogical('ROB1', Opcode.ADD, 11, 13))
        self.assertTrue(unit.full(),
                        'IntegerUnit should be full after being fed')
        unit.flush()
        self.assertFalse(unit.full(),
                        'IntegerUnit should not be full after flush')
