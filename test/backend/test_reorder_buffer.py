import math
import random
import unittest

from procsim.backend.queues.load_store_queue import LoadStoreQueue
from procsim.backend.reorder_buffer import ReorderBuffer
from procsim.backend.queues.reservation_station import ReservationStation
from procsim.backend.result import Result
from procsim.branch.branch_info import BranchInfo
from procsim.config import load_config
from procsim.core.pipeline_timing import PipelineTiming
from procsim.cpu.register_file import RegisterFile
from procsim.cpu.vector_register_file import VectorRegisterFile
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode
from procsim.memory.sparse import SparseMemory
from test.backend.bus_log import BusLog
from test.core.feed_log import FeedLog
from test.core.flushable_log import FlushableLog


def zero_registers():
    return {'x%d' % index: 0 for index in range(32)}


def default_timing():
    return PipelineTiming.from_config(load_config(None))


class TestReorderBuffer(unittest.TestCase):

    def setUp(self):
        self.rf = RegisterFile(32, gpr_prefix='x', init_values=zero_registers())
        self.memory = SparseMemory()
        self.bus = BusLog()
        self.log = FeedLog()
        self.lsq = LoadStoreQueue(self.memory, self.bus, capacity=32)
        self.timing = default_timing()
        self.next_pc = 0

    def generate_add(self, cap=None):
        ins = RiscvInstruction(Opcode.ADD,
                               self.next_pc,
                               rd=random.randint(1, 31),
                               rs1=random.randint(0, 31),
                               rs2=random.randint(0, 31))
        self.next_pc += 4
        return ins

    def test_invalid_capacity(self):
        """Test exception thrown when initialized with invalid capacity."""
        for _ in range(100):
            invalid = random.randint(-1000, 0)
            with self.assertRaises(ValueError):
                ReorderBuffer(self.rf, self.log, self.lsq,
                              capacity=invalid, timing=self.timing)

    def test_feed_full(self):
        """Test full operation when feeding Instructions."""
        for rob_capacity in [1, 5, 25, 200]:
            for rs_capacity in [1, 5, 25, 200]:
                for lsq_capacity in [1, 5, 25, 200]:
                    register_limit = min(rob_capacity, rs_capacity)

                    rs = ReservationStation(capacity=rs_capacity)
                    lsq = LoadStoreQueue(self.memory,
                                         self.bus,
                                         capacity=lsq_capacity)
                    rob = ReorderBuffer(self.rf,
                                        rs,
                                        lsq,
                                        capacity=rob_capacity,
                                        timing=self.timing)

                    for _ in range(register_limit):
                        ins = self.generate_add()
                        self.assertFalse(rob.full(ins),
                                         'ReorderBuffer should not be full after < %d feeds' % register_limit)
                        rob.feed(ins)
                    self.assertTrue(rob.full(self.generate_add()),
                                    'ReorderBuffer should be full after %d feeds' % register_limit)
                    with self.assertRaises(AssertionError):
                        rob.feed(self.generate_add())

    def test_get_queue_id(self):
        """Test that _get_queue_id throws an error on wrap-around."""
        for capacity in [1, 5, 25, 200]:
            rob = ReorderBuffer(self.rf, self.log, self.lsq,
                                capacity=capacity, timing=self.timing)
            for _ in range(capacity):
                rob._get_queue_id()
            with self.assertRaises(AssertionError):
                rob._get_queue_id()

    def test_instructions_removed_from_queue_on_commit(self):
        """Test that commit frees a slot in the ROB."""
        for capacity in [1, 5, 25, 200]:
            log = FeedLog()
            rob = ReorderBuffer(self.rf, log, self.lsq, capacity=capacity,
                                width=4, timing=self.timing)
            # Half fill.
            for _ in range(capacity // 2):
                rob.feed(self.generate_add())
            rob.tick()  # Instructions now in current queue.
            # Remove all fed from ROB queue by giving values.
            self.assertEqual(capacity // 2, len(log.log))
            for ins in log.log:
                rob.receive(Result(ins.tag, 5))
            for _ in range(math.ceil(capacity / rob.width)):
                rob.tick()
            # Should now be able to feed capacity instructions.
            for _ in range(capacity):
                rob.feed(self.generate_add())

    def test_inorder_commit(self):
        """Ensure instruction Results are committed in-order."""
        for _ in range(30):
            for capacity in [1, 5, 25, 200]:
                # Initialize test components.
                self.log.reset()
                act_rf = RegisterFile(32, gpr_prefix='x',
                                      init_values=zero_registers())
                exp_rf = RegisterFile(32, gpr_prefix='x',
                                      init_values=zero_registers())
                width = random.randint(1, 2 * capacity)
                rob = ReorderBuffer(act_rf,
                                    self.log,
                                    self.lsq,
                                    capacity=capacity,
                                    width=width,
                                    timing=self.timing)

                # Feed instructions into ROB.
                n_ins = min(random.randint(1, capacity), 32)
                register_names = []
                for _ in range(n_ins):
                    add = self.generate_add()
                    register_names.append(add.rd)
                    rob.feed(add)
                rob.tick()

                # Generate a Result value for each fed instruction.
                result_vals = [random.randint(1, 10000) for _ in range(n_ins)]

                # Publish all but first result in reverse order to ROB. Should be
                # no updates to act_rf as the first instruction is stalled!
                for i in reversed(range(1, n_ins)):
                    rob.receive(Result(self.log.log[i].tag, result_vals[i]))
                    rob.tick()
                    self.assertEqual(exp_rf, act_rf)

                # Publish result of first instruction - all can now be committed in
                # turn.
                rob.receive(Result(self.log.log[0].tag, result_vals[0]))

                # Group updates into ROB width chunks.
                updates = list(zip(register_names, result_vals))
                group_updates = [updates[i:i + rob.width]
                                 for i in range(0, len(updates), rob.width)]

                # Ensure in-order commit of width instructions per tick.
                for group in group_updates:
                    rob.tick()
                    for (name, result) in group:
                        exp_rf[name] = result
                    self.assertEqual(exp_rf, act_rf)
                rob.tick()

    def test_conditional_instructions_correct_prediction_commit(self):
        """Test Conditional Instructions with correct predicate commit OK."""
        # Initialize units.
        rs = FeedLog()
        lsq = FeedLog()
        rob = ReorderBuffer(self.rf, rs, lsq, capacity=32, timing=self.timing)
        self.rf['x4'] = 0
        self.rf['x5'] = 0

        # Initialize instructions to be fed.
        cond = RiscvInstruction(Opcode.BLT, 0, rs1=4, rs2=5, imm=8)
        cond.branch_info = BranchInfo(False, 8, 4, 0)
        add = RiscvInstruction(Opcode.ADDI, 4, rd=1, rs1=1, imm=1)

        # Feed pairs of (cond, add) instructions.
        n_pairs = 5
        for _ in range(n_pairs):
            rob.feed(cond)
            rob.feed(add)
        rob.tick()  # Insert into current queue.

        # Receive result for each pair in turn.
        r1_value = 0
        for i in range(0, n_pairs, 2):
            rob.receive(Result(rs.log[i].tag, False))
            rob.receive(Result(rs.log[i + 1].tag, r1_value))
            rob.tick()
            self.assertEqual(self.rf['x1'], r1_value)
            r1_value += 1

    def test_conditional_instructions_incorrect_prediction_no_commit(self):
        """Test that Conditional Instructions with incorrect predicate do not commit."""
        # Initialize units.
        root = FlushableLog()
        rs = FeedLog()
        lsq = FeedLog()
        rob = ReorderBuffer(self.rf, rs, lsq, capacity=32, timing=self.timing)
        rob.set_pipeline_flush_root(root)
        self.rf['x4'] = 0
        self.rf['x5'] = 10

        # Initialize instructions to be fed.
        cond = RiscvInstruction(Opcode.BLT, 0, rs1=4, rs2=5, imm=100)
        cond.branch_info = BranchInfo(False, 100, 4, 0)
        add = RiscvInstruction(Opcode.ADDI, 4, rd=1, rs1=1, imm=1)

        # Feed pairs of (cond, add) instructions.
        n_pairs = 5
        for _ in range(n_pairs):
            rob.feed(cond)
            rob.feed(add)
        rob.tick()  # Insert into current queue.

        # Receive result for each pair in turn.
        for i in range(0, n_pairs, 2):
            rob.receive(Result(rs.log[i].tag, True))
            rob.receive(Result(rs.log[i + 1].tag, 0))
            rob.tick()
            self.assertEqual(self.rf['x1'], 0)
        self.assertEqual(self.rf['pc'], 100)

    def test_read_conflict_leaves_dispatch_unmodified_until_retry(self):
        rf = RegisterFile(4, gpr_prefix='x', n_banks=1, read_ports=1)
        self.log.reset()
        rob = ReorderBuffer(rf, self.log, self.lsq, capacity=4,
                            timing=self.timing)
        ins = RiscvInstruction(Opcode.ADD, 0, rd=3, rs1=0, rs2=1)
        self.assertEqual(rf.request_read(['x1']), {'x1': 0})

        self.assertFalse(rob.feed(ins))
        self.assertEqual(rob.n_issued, 0)
        self.assertIsNone(rob.future_head_id)
        self.assertEqual(rob.future_tail_id, 0)
        self.assertEqual(rob.register_alias_table, {})
        self.assertEqual(rob.future_queue, {})
        self.assertEqual(self.log.log, [])

        rf.trigger()
        self.assertTrue(rob.feed(ins))
        self.assertEqual(rob.n_issued, 1)
        self.assertEqual(rob.register_alias_table, {'x3': 'ROB0'})
        self.assertEqual(len(rob.future_queue), 1)
        self.assertEqual(len(self.log.log), 1)

    def test_write_conflict_retries_commit_in_order(self):
        rf = RegisterFile(3, gpr_prefix='x', n_banks=1, write_ports=1)
        self.log.reset()
        rob = ReorderBuffer(rf, self.log, self.lsq, capacity=4, width=4,
                            timing=self.timing)
        self.assertTrue(rob.feed(RiscvInstruction(Opcode.ADDI, 0, rd=1, rs1=0, imm=1)))
        self.assertTrue(rob.feed(RiscvInstruction(Opcode.ADDI, 4, rd=2, rs1=0, imm=2)))
        rob.tick()
        rob.receive(Result(self.log.log[0].tag, 10))
        rob.receive(Result(self.log.log[1].tag, 20))

        rob.tick()
        self.assertEqual(rob.n_committed, 1)
        self.assertEqual(rf['x1'], 10)
        self.assertEqual(rf['x2'], 0)
        self.assertEqual(rob.current_head_id, 1)
        self.assertIn('ROB1', rob.future_queue)
        self.assertEqual(rob.register_alias_table, {'x2': 'ROB1'})

        rf.trigger()
        rob.tick()
        self.assertEqual(rob.n_committed, 2)
        self.assertEqual(rf['x2'], 20)
        self.assertNotIn('ROB1', rob.future_queue)
        self.assertEqual(rob.register_alias_table, {})

    def test_memory_order_replay_preserves_older_entries(self):
        root = FlushableLog()
        rs = ReservationStation(capacity=8)
        lsq = LoadStoreQueue(self.memory, self.bus, capacity=8,
                             data_forwarding=False)
        rob = ReorderBuffer(self.rf, rs, lsq, capacity=8, timing=self.timing)
        rob.set_pipeline_flush_root(root)
        self.rf['x2'] = 0
        self.rf['x3'] = 7

        branch = RiscvInstruction(Opcode.BEQ, 0, rs1=0, rs2=0, imm=8)
        branch.branch_info = BranchInfo(False, 8, 4, 0)
        older_alu = RiscvInstruction(Opcode.ADDI, 4, rd=1, rs1=0, imm=1)
        store = RiscvInstruction(Opcode.SW, 8, rs1=2, rs2=3)
        load = RiscvInstruction(Opcode.LW, 12, rd=4, rs1=2)
        younger_alu = RiscvInstruction(Opcode.ADDI, 16, rd=5, rs1=0, imm=1)
        for instruction in (branch, older_alu, store, load, younger_alu):
            self.assertTrue(rob.feed(instruction))
        for memory_instruction in lsq.future_queue:
            memory_instruction.DELAY = 1

        rob.tick()
        for _ in range(3):
            lsq.tick()
        self.assertEqual(lsq.completed_speculative_loads[1], {0, 1, 2, 3})

        rob.receive(Result('ROB0', False))
        rob.tick()
        lsq.tick()
        self.assertEqual(rob.memory_order_violation_uid, 1)
        rob.tick()

        self.assertEqual(root.n_replay, 1)
        self.assertEqual(rob.n_memory_order_violations, 1)
        self.assertEqual(list(rob.future_queue), ['ROB1', 'ROB2'])
        self.assertEqual(rob.current_head_id, 1)
        self.assertEqual(rob.future_tail_id, 3)
        self.assertEqual(rob.register_alias_table, {'x1': 'ROB1'})
        self.assertEqual(self.rf['pc'], 12)
        self.assertEqual([ins.uid for ins in lsq.future_queue], [0])
        self.assertNotIn(1, lsq.completed_speculative_loads)

    def test_vector_operands_use_independent_register_file(self):
        vector_rf = VectorRegisterFile()
        vector_rf['v1'] = (1, 2, 3, 4)
        vector_rf['v2'] = (10, 20, 30, 40)
        reservation_station = FeedLog()
        rob = ReorderBuffer(self.rf, reservation_station, self.lsq,
                            vector_register_file=vector_rf,
                            timing=self.timing)
        instruction = RiscvInstruction(Opcode.VADD_VV, 0,
                                       rd=3, rs1=1, rs2=2)
        rob.feed(instruction)

        back_end_instruction = reservation_station.log[0]
        self.assertEqual(back_end_instruction.vector, (10, 20, 30, 40))
        self.assertEqual(back_end_instruction.operand, (1, 2, 3, 4))
        self.assertEqual(vector_rf.n_read_operands, 2)
        self.assertEqual(self.rf.n_read_requests, 0)

        result_value = (11, 22, 33, 44)
        rob.receive(Result('ROB0', result_value))
        rob.tick()
        rob.tick()
        self.assertEqual(vector_rf['v3'], result_value)
        self.assertEqual(vector_rf.n_write_requests, 1)
        self.assertEqual(self.rf.n_write_requests, 0)
        self.assertNotIn('v3', self.rf.registers)

    def test_flush(self):
        """Ensure flush of ReorderBuffer, LoadStoreQueue and ReservationStation."""
        rs = FlushableLog()
        rs.full = lambda: False
        rs.feed = lambda x: None
        lsq = FlushableLog()
        lsq.full = lambda: False
        lsq.feed = lambda x: None

        for rob_capacity in [1, 5, 25, 200]:
            for rs_capacity in [1, 5, 25, 200]:
                for lsq_capacity in [1, 5, 25, 200]:
                    register_limit = min(rob_capacity, rs_capacity)

                    rs.reset()
                    lsq.reset()
                    rob = ReorderBuffer(self.rf, rs, lsq,
                                        capacity=rob_capacity,
                                        timing=self.timing)

                    for _ in range(register_limit):
                        rob.feed(self.generate_add())
                    rob.flush()
                    self.assertFalse(rob.full(self.generate_add()),
                                     'ReorderBuffer should not be full after flush')
                    self.assertEqual(rs.n_flush, 1,
                                     'ReorderBuffer must flush ReservationStation')
                    self.assertEqual(lsq.n_flush, 1,
                                     'ReorderBuffer must flush LoadStoreQueue')
