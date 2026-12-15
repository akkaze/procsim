import csv
import os
import tempfile
import unittest

from procsim.core.tracing.trace import PerformanceTracer


class _FakeSoC:
    def __init__(self):
        self.processor = type('P', (), {})()
        rob = type('R', (), {})()
        rob.n_committed = 0
        rob.n_branch_correct = 0
        rob.n_branch_incorrect = 0
        rob.current_queue = {}
        self.processor.reorder_buffer = rob
        self.processor.fetch = type('F', (), {'n_instructions_fetched': 0})()
        self.processor.l1i = type('C', (), {'n_accesses': 0, 'n_hits': 0})()
        self.processor.l1d = type('C', (), {'n_accesses': 0, 'n_hits': 0})()
        self.clock = type('K', (), {'n_ticks': 0})()
        self.bottleneck = type('B', (), {'current_reason': None})()


class TestPerformanceTracer(unittest.TestCase):

    def test_operate_records_per_cycle_deltas(self):
        soc = _FakeSoC()
        tracer = PerformanceTracer(soc)
        for i in range(3):
            soc.clock.n_ticks = i + 1
            soc.processor.reorder_buffer.n_committed += 2
            soc.processor.fetch.n_instructions_fetched += 3
            soc.processor.reorder_buffer.current_queue = {j: j
                                                          for j in range(i)}
            soc.bottleneck.current_reason = 'throughput'
            tracer.operate()
        self.assertEqual(len(tracer.rows), 3)
        self.assertEqual([r[0] for r in tracer.rows], [1, 2, 3])
        self.assertEqual([r[1] for r in tracer.rows], [2, 2, 2])
        self.assertEqual([r[2] for r in tracer.rows], [3, 3, 3])
        self.assertEqual([r[3] for r in tracer.rows], [0, 1, 2])
        self.assertEqual(tracer.rows[0][10], 'throughput')

    def test_write_csv(self):
        soc = _FakeSoC()
        tracer = PerformanceTracer(soc)
        soc.clock.n_ticks = 1
        soc.processor.reorder_buffer.n_committed += 1
        soc.bottleneck.current_reason = 'throughput'
        tracer.operate()
        fd, path = tempfile.mkstemp(suffix='.csv')
        os.close(fd)
        try:
            tracer.write_csv(path)
            with open(path) as handle:
                rows = list(csv.reader(handle))
            # Read the header through the instance: a compiled class exposes
            # class attributes as descriptors, so ``PerformanceTracer.FIELDS``
            # is only reachable via instance or attribute lookup.
            self.assertEqual(rows[0], list(tracer.FIELDS))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1][0], '1')
            self.assertEqual(rows[1][1], '1')
        finally:
            os.unlink(path)


if __name__ == '__main__':
    unittest.main()
