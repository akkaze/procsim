import random
import unittest

from procsim.backend.instructions.memory.load import Load
from procsim.backend.instructions.memory.store import Store
from procsim.backend.queues.load_store_queue import LoadStoreQueue
from procsim.backend.result import Result
from procsim.memory.sparse import SparseMemory
from test.backend.bus_log import BusLog


class PendingMemory:
    is_timed = True

    def __init__(self):
        self.pending = None
        self.ready = False

    def request(self, instruction):
        if self.pending is not None:
            return False
        self.pending = instruction
        return True

    def complete(self, instruction):
        if not self.ready or self.pending is not instruction:
            return False
        self.pending = None
        return True


class TestLoadStoreQueue(unittest.TestCase):

    def setUp(self):
        self.memory_uid = 0
        self.memory = SparseMemory()
        self.reset_memory()
        self.bus = BusLog()

    def test_invalid_capacity(self):
        """Test exception thrown when initialized with invalid capacity."""
        for _ in range(100):
            invalid = random.randint(-1000, 0)
            with self.assertRaises(ValueError):
                LoadStoreQueue(self.memory, self.bus, invalid)

    def test_feed_full(self):
        """Test full method when feeding Instructions."""
        for capacity in [1, 5, 25, 200]:
            lsq = LoadStoreQueue(self.memory, self.bus, capacity)
            for _ in range(capacity):
                self.assertFalse(lsq.full(),
                                 'LoadStoreQueue should not be full after < %d feeds' % capacity)
                lsq.feed(self.generate_load(capacity))
            self.assertTrue(lsq.full(),
                            'LoadStoreQueue should be full after %d feeds' % capacity)
            with self.assertRaises(AssertionError):
                lsq.feed(self.generate_load(capacity))

    def test_instructions_receive_published_results(self):
        """Test Instructions receive published results OK."""
        load = Load('ROB1', 'ROB2')
        store = Store('ROB3', 'ROB1', 'ROB2')
        lsq = LoadStoreQueue(self.memory, self.bus, 32)
        lsq.feed(load)
        lsq.feed(store)
        lsq.tick()

        lsq.receive(Result('ROB2', 10))
        self.assertEqual(load.address, 10)
        self.assertEqual(store.value, 10)

    def test_load_execute_correct_result_and_delay(self):
        """Test that the correct Load Result is published after DELAY ticks."""
        for _ in range(50):
            for delay in [1, 5, 25, 200]:
                self.bus.reset()
                address = random.randint(0, 124)
                load = Load('ROB1', address, uid=self.memory_uid)
                self.memory_uid += 1
                load.DELAY = delay
                self.memory.write(address, random.randint(0, 10000), 4)
                lsq = LoadStoreQueue(self.memory, self.bus, 32)
                lsq.feed(load)
                for _ in range(delay):
                    lsq.tick()
                    self.assertListEqual(self.bus.log, [])
                lsq.tick()
                self.assertListEqual(self.bus.log,
                                     [load.execute(self.memory)])

    def test_store_execute_correct_result_and_delay(self):
        """Test that the correct Store Result is written to Memory."""
        for _ in range(50):
            for delay in [1, 5, 25, 200]:
                self.bus.reset()
                address = random.randint(0, 124)
                value = random.randint(1, 10000)
                store = Store('tag', address, value, uid=self.memory_uid)
                self.memory_uid += 1
                store.DELAY = delay
                lsq = LoadStoreQueue(self.memory, self.bus, 32)
                lsq.feed(store)
                for _ in range(delay):
                    lsq.tick()
                lsq.tick()
                self.assertEqual(self.memory.read(address, 4), value)

    def test_inorder_execute(self):
        """Ensure Loads are executed and published in-order."""
        capacity = 16
        lsq = LoadStoreQueue(self.memory, self.bus, capacity)
        # Fill LSQ with Loads whose addresses do not depend on results.
        instructions = []
        for _ in range(capacity):
            instructions.append(
                Load('ROB%d' % len(instructions),
                     random.randint(0, 124),
                     uid=self._next_uid()))
        exp_results = [ins.execute(self.memory) for ins in instructions]

        for ins in instructions:
            lsq.feed(ins)
        lsq.tick()
        # Tick max # times req. for all Instructions to have completed.
        for _ in range(sum([ins.DELAY for ins in instructions])):
            lsq.tick()
        self.assertListEqual(self.bus.log, exp_results)

    def test_speculative_load_replay_on_byte_overlap(self):
        """An older store replays a younger load that read stale bytes."""
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=4)
        violations = []
        lsq.memory_order_violation_handler = violations.append
        self.memory.write(0, 0xaabbccdd, 4)
        store = Store('ROB0', 'ROB9', 0x11223344,
                      uid=0, spec_exec=True, size=4)
        load = Load('ROB1', 2, uid=1, spec_exec=True,
                    size=2, signed=False)
        store.DELAY = 1
        load.DELAY = 1
        lsq.feed(store)
        lsq.feed(load)

        for _ in range(3):
            lsq.tick()
        self.assertEqual(self.bus.log, [Result('ROB1', 0xaabb)])
        self.assertEqual(lsq.completed_speculative_loads[1], {2, 3})
        self.assertEqual(violations, [])

        lsq.receive(Result('ROB9', 0))
        lsq.speculative_execution_off(0)
        lsq.speculative_execution_off(1)
        lsq.tick()
        self.assertEqual(violations, [1])
        self.assertEqual(self.memory.read(0, 4), 0xaabbccdd)

        lsq.flush([1])
        self.assertEqual([ins.uid for ins in lsq.future_queue], [0])
        for _ in range(2):
            lsq.tick()
        self.assertEqual(self.memory.read(0, 4), 0x11223344)

    def test_nonoverlapping_speculative_load_does_not_replay(self):
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=4)
        violations = []
        lsq.memory_order_violation_handler = violations.append
        store = Store('ROB0', 0, 99, uid=0, spec_exec=True)
        load = Load('ROB1', 4, uid=1, spec_exec=True)
        store.DELAY = 1
        load.DELAY = 1
        lsq.feed(store)
        lsq.feed(load)

        for _ in range(3):
            lsq.tick()
        lsq.speculative_execution_off(0)
        lsq.speculative_execution_off(1)
        for _ in range(2):
            lsq.tick()

        self.assertEqual(violations, [])
        self.assertEqual(self.memory.read(0, 4), 99)

    def test_flush_drains_cancelled_memory_request_without_result(self):
        memory = PendingMemory()
        lsq = LoadStoreQueue(memory, self.bus, capacity=2)
        load = Load('ROB0', 0, uid=0, spec_exec=True)
        load.DELAY = 1
        lsq.feed(load)
        for _ in range(3):
            lsq.tick()
        self.assertTrue(load.memory_pending)

        lsq.flush()
        self.assertEqual(lsq.current_queue, [])
        self.assertEqual(lsq.future_queue, [])
        self.assertEqual(lsq.cancelled_memory, [load])

        memory.ready = True
        lsq.tick()
        self.assertEqual(lsq.cancelled_memory, [])
        self.assertIsNone(memory.pending)
        self.assertEqual(self.bus.log, [])

    def test_load_forwards_from_unexecuted_store(self):
        """A Load reads a speculative Store's operand without waiting."""
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=4)
        self.memory.write(0, 0x11111111, 4)
        store = Store('ROB0', 0, 0x22334455, uid=0, spec_exec=True)
        load = Load('ROB1', 0, uid=1, spec_exec=True)
        store.DELAY = 1
        load.DELAY = 1
        lsq.feed(store)
        lsq.feed(load)

        lsq.tick()
        lsq.tick()

        self.assertEqual(self.bus.log, [Result('ROB1', 0x22334455)])
        self.assertEqual(lsq.n_forwarded_loads, 1)
        self.assertEqual(self.memory.read(0, 4), 0x11111111,
                         'The speculative Store must not reach memory')
        self.assertEqual(lsq.completed_speculative_loads, {})
        self.assertEqual(lsq.spec_exec, {0: True})

    def test_forwarded_load_sign_extends_youngest_store(self):
        """Forwarding uses the youngest covering Store and sign-extends."""
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=4)
        self.memory.write(0, 0, 4)
        older = Store('ROB0', 0, 0x11, uid=0, spec_exec=True, size=1)
        younger = Store('ROB1', 0, 0x80, uid=1, spec_exec=True, size=1)
        load = Load('ROB2', 0, uid=2, spec_exec=True, size=1, signed=True)
        for instruction in (older, younger, load):
            instruction.DELAY = 1
            lsq.feed(instruction)

        lsq.tick()
        lsq.tick()

        self.assertEqual(self.bus.log, [Result('ROB2', 0xffffff80)])

    def test_forwarding_disabled_falls_back_to_memory(self):
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=4,
                             data_forwarding=False)
        self.memory.write(0, 0x11111111, 4)
        store = Store('ROB0', 0, 0x22334455, uid=0, spec_exec=True)
        load = Load('ROB1', 0, uid=1, spec_exec=True)
        store.DELAY = 1
        load.DELAY = 1
        lsq.feed(store)
        lsq.feed(load)

        lsq.tick()
        lsq.tick()

        self.assertEqual(self.bus.log, [Result('ROB1', 0x11111111)])
        self.assertEqual(lsq.n_forwarded_loads, 0)

    def generate_load(self, capacity):
        return Load('ROB%d' % random.randint(0, capacity - 1),
                    random.randint(0, 124),
                    uid=self._next_uid())

    def generate_store(self, capacity):
        return Store('ROB%d' % random.randint(0, capacity - 1),
                     random.randint(0, 124),
                     random.randint(1, 10000),
                     uid=self._next_uid())

    def _next_uid(self):
        uid = self.memory_uid
        self.memory_uid += 1
        return uid

    def reset_memory(self):
        for i in range(128):
            self.memory.write(i, i, 1)

    def test_flush(self):
        """Ensure flush flushes speculative Instructions from the LoadStoreQueue."""
        for capacity in [5, 25, 200]:
            lsq = LoadStoreQueue(self.memory, self.bus, capacity)
            # Fill to capacity.
            for i in range(capacity):
                ins = self.generate_load(capacity)
                if i > capacity // 2:
                    ins.spec_exec = True
                lsq.feed(ins)
            lsq.tick()
            # Flush speculative instructions.
            lsq.flush()
            self.assertFalse(lsq.full(),
                             'LoadStoreQueue should not be full after flush')
            # Refill to capacity.
            for _ in range((capacity - 1) // 2):
                lsq.feed(self.generate_load(capacity))
            self.assertTrue(lsq.full(),
                            'LoadStoreQueue should be full after refill')

    def test_store_no_speculative_commit(self):
        """Ensure Stores do not commit before speculative execution off."""
        lsq = LoadStoreQueue(self.memory, self.bus, 5)

        address = 0
        new_value = 100
        ins = Store('ROB1', address, new_value, uid=0, spec_exec=True)

        self.memory.write(address, new_value - 1, 4)

        lsq.feed(ins)
        lsq.tick()

        for _ in range(ins.DELAY):
            lsq.tick()
            self.assertNotEqual(self.memory.read(address, 4), new_value)

        lsq.speculative_execution_off(0)
        for _ in range(ins.DELAY):
            lsq.tick()
        self.assertEqual(self.memory.read(address, 4), new_value)
