import unittest

from procsim.frontend.decode import Decode
from procsim.frontend.instruction import FetchedInstruction
from procsim.frontend.stage_queue import StageQueue
from test.frontend.utils import ReorderBufferStub, encode_i


def food(pc):
    """Build a fetched instruction record with a unique destination."""
    return FetchedInstruction(pc=pc, instruction_word=encode_i(1, 0, pc, 0))


class PipelineHarness:
    """Drive a StageQueue and its Decode stage like the Clock does."""

    def __init__(self, stages, width=2, stage_latency=1, capacity=8):
        self.rob = ReorderBufferStub()
        self.decode = Decode(self.rob, capacity=capacity, width=width,
                             stage_latency=stage_latency)
        self.queue = StageQueue(self.decode, stages, width=width,
                                stage_latency=stage_latency)

    def tick(self):
        self.queue.operate()
        self.decode.operate()
        self.queue.trigger()
        self.decode.trigger()


class TestStageQueue(unittest.TestCase):

    def test_registers_and_decode_form_the_pipeline_depth(self):
        for stages in (1, 2, 4):
            with self.subTest(stages=stages):
                harness = PipelineHarness(stages)
                harness.queue.feed(food(0))
                depth = stages + 1
                for _ in range(depth):
                    harness.tick()
                self.assertEqual(harness.rob.log, [],
                                 'Instruction left the pipeline too early')
                harness.tick()
                self.assertEqual(len(harness.rob.log), 1)

    def test_throughput_survives_pipeline_registers(self):
        harness = PipelineHarness(stages=2, width=2)
        for pc in range(4):
            harness.queue.feed(food(pc))
            if (pc + 1) % 2 == 0:
                harness.tick()

        # Three stages fill in three cycles, then two leave per cycle.
        harness.tick()
        self.assertEqual(harness.rob.log, [])
        harness.tick()
        self.assertEqual(len(harness.rob.log), 2)
        harness.tick()
        self.assertEqual(len(harness.rob.log), 4)

    def test_stage_latency_scales_every_stage(self):
        harness = PipelineHarness(stages=1, stage_latency=2)
        harness.queue.feed(food(0))
        for _ in range(4):
            harness.tick()
        self.assertEqual(harness.rob.log, [],
                         'Two stages of two cycles need four cycles')
        harness.tick()
        self.assertEqual(len(harness.rob.log), 1)

    def test_full_reports_the_feed_port(self):
        harness = PipelineHarness(stages=2, width=2)
        self.assertFalse(harness.queue.full())
        harness.queue.feed(food(0))
        harness.queue.feed(food(1))
        self.assertTrue(harness.queue.full())
        with self.assertRaises(AssertionError):
            harness.queue.feed(food(2))

        harness.tick()
        self.assertFalse(harness.queue.full())

    def test_flush_clears_registers_and_flushes_decode(self):
        harness = PipelineHarness(stages=2)
        harness.queue.feed(food(0))
        harness.tick()
        harness.queue.flush()

        self.assertEqual(harness.queue.fed, [])
        self.assertTrue(all(not register
                            for register in harness.queue.registers))
        self.assertEqual(harness.rob.n_flush, 1)

        for _ in range(3):
            harness.tick()
        self.assertEqual(harness.rob.log, [])


if __name__ == '__main__':
    unittest.main()
