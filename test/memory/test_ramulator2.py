import unittest

from procsim.memory.ramulator2 import Ramulator2


class FakeSimulation:
    def __init__(self, fail_once=None):
        self.fail_once = set(fail_once or [])
        self.failed = set()
        self.calls = []
        self.completions = []

    def send(self, uid, address, is_write, size_bytes):
        self.calls.append((uid, address, is_write, size_bytes))
        if uid in self.fail_once and uid not in self.failed:
            self.failed.add(uid)
            return False
        return True

    def tick(self):
        pass

    def take_completions(self):
        completions = self.completions
        self.completions = []
        return completions


class FakeMemory:
    def __init__(self):
        self.completed = []

    def dram_complete(self, uid):
        self.completed.append(uid)


class TestRamulator2Bursts(unittest.TestCase):
    def make_ramulator(self, fail_once=None):
        ramulator = Ramulator2.__new__(Ramulator2)
        ramulator.simulation = FakeSimulation(fail_once=fail_once)
        ramulator.memory = FakeMemory()
        ramulator.transaction_bytes = 64
        ramulator.bursts = {}
        ramulator.request_bursts = {}
        ramulator.sequence = 0
        ramulator.n_ticks = 0
        ramulator.n_read_transactions = 0
        ramulator.n_write_transactions = 0
        return ramulator

    def test_large_burst_is_split_and_completion_is_aggregated(self):
        ramulator = self.make_ramulator()

        self.assertTrue(ramulator.send(7, 128, False, 160))
        self.assertEqual(ramulator.simulation.calls, [
            (0, 128, False, 64),
            (1, 192, False, 64),
            (2, 256, False, 32),
        ])
        self.assertEqual(ramulator.n_read_transactions, 3)
        self.assertEqual(ramulator.n_write_transactions, 0)

        ramulator.simulation.completions = [1]
        ramulator.operate()
        self.assertEqual(ramulator.memory.completed, [])
        ramulator.simulation.completions = [0, 2]
        ramulator.operate()
        self.assertEqual(ramulator.memory.completed, [7])

    def test_partial_acceptance_retries_only_unaccepted_chunk(self):
        ramulator = self.make_ramulator(fail_once=[1])

        self.assertFalse(ramulator.send(9, 0, True, 128))
        self.assertEqual([call[0] for call in ramulator.simulation.calls], [0, 1])
        self.assertTrue(ramulator.send(9, 0, True, 128))
        self.assertEqual([call[0] for call in ramulator.simulation.calls], [0, 1, 1])
        self.assertEqual(ramulator.simulation.calls[1], ramulator.simulation.calls[2])
        self.assertEqual(ramulator.n_write_transactions, 2)
        self.assertEqual(ramulator.n_read_transactions, 0)

        ramulator.simulation.completions = [0]
        ramulator.operate()
        self.assertEqual(ramulator.memory.completed, [])
        ramulator.simulation.completions = [1]
        ramulator.operate()
        self.assertEqual(ramulator.memory.completed, [9])


if __name__ == '__main__':
    unittest.main()
