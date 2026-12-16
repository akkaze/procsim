import unittest

from procsim.branch.branch_info import BranchInfo
from procsim.branch.static.always_taken import AlwaysTaken
from procsim.branch.static.back_taken_forward_not import BackTakenForwardNot
from procsim.branch.static.never_taken import NeverTaken
from procsim.cpu.cache import CacheRequest, RequestId
from procsim.memory.sparse import SparseMemory
from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import Opcode
from procsim.frontend.fetch import Fetch
from procsim.cpu.register_file import RegisterFile
from test.frontend.utils import (EBREAK_WORD, ECALL_WORD, DecodeStub,
                                  encode_b, encode_i, encode_j, encode_r,
                                  write_program)

PROGRAM = [encode_i(1, 0, 5, 0),        # 0x00 addi x1, x0, 5
           encode_i(2, 1, 1, 0),        # 0x04 addi x2, x1, 1
           encode_r(3, 1, 2, 0),        # 0x08 add x3, x1, x2
           encode_r(4, 3, 2, 0, 0x20),  # 0x0c sub x4, x3, x2
           EBREAK_WORD]                 # 0x10 ebreak


class FakeInstructionCache:
    """Instruction cache double that completes after a number of polls.

    Args:
        memory: Memory the cache reads instruction words from.
        latency: Number of extra polls before a request completes.
    """

    def __init__(self, memory, latency=0):
        self.memory = memory
        self.latency = latency
        self.pending = None
        self.remaining = 0
        self.blocked = False
        self.requested = []
        self.reads = []

    def request(self, request):
        if self.blocked or self.pending is not None:
            return False
        self.pending = request
        self.remaining = self.latency
        self.requested.append(request.address)
        return True

    def complete(self, request):
        if self.pending is None or self.pending.uid != request.uid:
            return False
        if self.remaining > 0:
            self.remaining -= 1
            return False
        self.pending = None
        return True

    def read(self, address, size=4):
        self.reads.append(address)
        return self.memory.read(address, size)


class TestFetch(unittest.TestCase):

    def setUp(self):
        self.reg_file = RegisterFile(32, gpr_prefix='x')
        self.decode = DecodeStub()

    def make_fetch(self, words, predictor=None, width=4, cache=None):
        memory = SparseMemory()
        write_program(memory, words)
        if predictor is None:
            predictor = NeverTaken()
        return Fetch(self.reg_file, memory, self.decode, predictor,
                     width=width, instruction_cache=cache)

    def test_sequential_fetch(self):
        for width in (1, 2, 4):
            with self.subTest(width=width):
                self.reg_file['pc'] = 0
                self.decode = DecodeStub()
                fetch = self.make_fetch(PROGRAM, width=width)

                fed = 0
                while fed < len(PROGRAM):
                    fetch.tick()
                    fed = min(len(PROGRAM), fed + width)
                    self.assertEqual([food.pc for food in self.decode.log],
                                     [4 * i for i in range(fed)])
                    self.assertEqual([food.instruction_word
                                      for food in self.decode.log],
                                     PROGRAM[:fed])
                    self.assertEqual([food.instruction_str
                                      for food in self.decode.log],
                                     [str(decode_instruction(word))
                                      for word in PROGRAM[:fed]])
                    self.assertEqual(self.reg_file['pc'],
                                     4 * min(fed, len(PROGRAM) - 1))

                # ebreak terminates fetching.
                self.assertTrue(fetch.stalled)
                fetch.tick()
                self.assertEqual(len(self.decode.log), len(PROGRAM))

    def test_fetch_food_contents(self):
        word = encode_i(1, 2, 5, 0)
        fetch = self.make_fetch([word], width=1)
        fetch.tick()

        self.assertEqual(len(self.decode.log), 1)
        food = self.decode.log[0]
        self.assertEqual(food.pc, 0)
        self.assertEqual(food.instruction_word, word)
        self.assertEqual(food.instruction.op, Opcode.ADDI)
        self.assertEqual(food.instruction_str, str(food.instruction))
        self.assertIsNone(food.branch_info)

    def test_width_limits_fetch_per_cycle(self):
        for width in (1, 2, 4):
            with self.subTest(width=width):
                self.reg_file['pc'] = 0
                self.decode = DecodeStub()
                fetch = self.make_fetch(PROGRAM, width=width)
                fetch.tick()
                self.assertEqual(len(self.decode.log), width)

    def test_decode_full_stalls_fetch(self):
        self.decode.is_full = True
        fetch = self.make_fetch(PROGRAM)
        fetch.tick()

        self.assertEqual(self.decode.log, [])
        self.assertEqual(self.reg_file['pc'], 0)

        self.decode.is_full = False
        fetch.tick()
        self.assertEqual(len(self.decode.log), 4)
        self.assertEqual(self.reg_file['pc'], 16)

    def test_conditional_branch_predicted_taken(self):
        program = [encode_b(1, 2, 8, 0),   # 0x00 beq x1, x2, +8
                   encode_i(5, 0, 1, 0),   # 0x04 not taken path
                   encode_i(6, 0, 2, 0),   # 0x08 taken path
                   EBREAK_WORD]            # 0x0c
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program, predictor=AlwaysTaken(), width=1)
        fetch.tick()

        self.assertEqual(self.decode.log[0].pc, 0)
        self.assertEqual(self.reg_file['pc'], 8)
        branch_info = self.decode.log[0].branch_info
        self.assertEqual(branch_info, BranchInfo(True, 8, 4, 0))
        self.assertIs(self.decode.log[0].instruction.branch_info,
                      branch_info)

        fetch.tick()
        self.assertEqual(self.decode.log[1].pc, 8)
        self.assertEqual(self.reg_file['pc'], 12)

    def test_conditional_branch_predicted_not_taken(self):
        program = [encode_b(1, 2, 8, 0),
                   encode_i(5, 0, 1, 0),
                   encode_i(6, 0, 2, 0),
                   EBREAK_WORD]
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program, predictor=NeverTaken(), width=1)
        fetch.tick()

        self.assertEqual(self.decode.log[0].branch_info,
                         BranchInfo(False, 8, 4, 0))
        self.assertEqual(self.reg_file['pc'], 4)

    def test_all_conditional_branches_are_predicted(self):
        cases = [(0, 'beq'), (1, 'bne'), (4, 'blt'),
                 (5, 'bge'), (6, 'bltu'), (7, 'bgeu')]
        for funct3, op in cases:
            with self.subTest(op=op):
                self.reg_file['pc'] = 0
                self.decode = DecodeStub()
                fetch = self.make_fetch([encode_b(1, 2, 8, funct3)],
                                        predictor=AlwaysTaken(),
                                        width=1)
                fetch.tick()
                self.assertEqual(self.decode.log[0].instruction.op,
                                 Opcode[op.upper()])
                self.assertEqual(self.reg_file['pc'], 8)

    def test_backward_branch_predicted_taken(self):
        program = [encode_i(1, 0, 1, 0),   # 0x00
                   encode_i(2, 0, 2, 0),   # 0x04
                   encode_b(1, 2, -8, 1),  # 0x08 bne x1, x2, -8
                   EBREAK_WORD]
        self.reg_file['pc'] = 8
        fetch = self.make_fetch(program, predictor=BackTakenForwardNot(),
                                width=1)
        fetch.tick()

        self.assertTrue(self.decode.log[0].branch_info.taken)
        self.assertEqual(self.reg_file['pc'], 0)

    def test_forward_branch_predicted_not_taken(self):
        program = [encode_b(1, 2, 8, 0),
                   encode_i(5, 0, 1, 0),
                   encode_i(6, 0, 2, 0),
                   EBREAK_WORD]
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program, predictor=BackTakenForwardNot(),
                                width=1)
        fetch.tick()

        self.assertFalse(self.decode.log[0].branch_info.taken)
        self.assertEqual(self.reg_file['pc'], 4)

    def test_jal_sets_pc(self):
        program = [encode_j(1, 12),        # 0x00 jal x1, +12
                   encode_i(5, 0, 1, 0),   # 0x04
                   encode_i(6, 0, 2, 0),   # 0x08
                   EBREAK_WORD]            # 0x0c
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program, width=1)
        fetch.tick()

        self.assertEqual(self.decode.log[0].instruction.op, Opcode.JAL)
        self.assertIsNone(self.decode.log[0].branch_info)
        self.assertEqual(self.reg_file['pc'], 12)

    def test_backward_jal_sets_pc(self):
        program = [encode_i(1, 0, 1, 0),   # 0x00
                   encode_i(2, 0, 2, 0),   # 0x04
                   encode_j(0, -8),        # 0x08 jal x0, -8
                   EBREAK_WORD]
        self.reg_file['pc'] = 8
        fetch = self.make_fetch(program, width=1)
        fetch.tick()

        self.assertEqual(self.reg_file['pc'], 0)

    def test_jalr_stalls_fetch(self):
        program = [encode_i(1, 2, 0, 0, 0x67),  # 0x00 jalr x1, 0(x2)
                   encode_i(5, 0, 1, 0),        # 0x04
                   EBREAK_WORD]
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program)
        fetch.tick()

        self.assertEqual(len(self.decode.log), 1)
        self.assertEqual(self.decode.log[0].instruction.op, Opcode.JALR)
        self.assertTrue(fetch.stalled)
        self.assertEqual(self.reg_file['pc'], 0,
                         'The jalr target is not known during fetch')

        fetch.tick()
        self.assertEqual(len(self.decode.log), 1)

    def test_flush_recovers_from_jalr_stall(self):
        program = [encode_i(1, 2, 0, 0, 0x67),
                   encode_i(5, 0, 1, 0),
                   EBREAK_WORD]
        self.reg_file['pc'] = 0
        fetch = self.make_fetch(program)
        fetch.tick()
        self.assertTrue(fetch.stalled)

        fetch.flush()
        self.assertFalse(fetch.stalled)
        self.assertEqual(self.decode.n_flush, 1, 'Fetch must flush Decode')

        # The ReorderBuffer redirects the PC when the jalr commits.
        self.reg_file['pc'] = 4
        fetch.tick()
        self.assertEqual(self.decode.log[1].pc, 4)

    def test_halts_stall_fetch(self):
        for word in (EBREAK_WORD, ECALL_WORD):
            with self.subTest(word='0x%08x' % word):
                self.reg_file['pc'] = 0
                self.decode = DecodeStub()
                fetch = self.make_fetch([word, encode_i(1, 0, 1, 0)])
                fetch.tick()

                self.assertEqual(len(self.decode.log), 1)
                self.assertTrue(fetch.stalled)
                self.assertEqual(self.reg_file['pc'], 0,
                                 'Fetch must not run past a halt')

                fetch.tick()
                self.assertEqual(len(self.decode.log), 1)

    def test_flush(self):
        fetch = self.make_fetch(PROGRAM)
        fetch.flush()
        self.assertEqual(self.decode.n_flush, 1)
        self.assertFalse(fetch.stalled)

    def test_misaligned_pc_raises(self):
        self.reg_file['pc'] = 2
        fetch = self.make_fetch(PROGRAM)
        with self.assertRaises(ValueError):
            fetch.tick()

    def test_cached_fetch(self):
        memory = SparseMemory()
        write_program(memory, PROGRAM)
        cache = FakeInstructionCache(memory, latency=0)
        fetch = Fetch(self.reg_file, memory, self.decode, NeverTaken(),
                      width=4, instruction_cache=cache)
        self.reg_file['pc'] = 0
        fetch.tick()

        self.assertEqual([food.pc for food in self.decode.log],
                         [0, 4, 8, 12])
        self.assertEqual(cache.requested, [0, 4, 8, 12])
        self.assertEqual(cache.reads, [0, 4, 8, 12])

        fetch.tick()
        self.assertEqual(self.decode.log[-1].pc, 16)
        self.assertTrue(fetch.stalled)

    def test_cached_fetch_waits_for_the_cache(self):
        memory = SparseMemory()
        write_program(memory, PROGRAM)
        cache = FakeInstructionCache(memory, latency=1)
        fetch = Fetch(self.reg_file, memory, self.decode, NeverTaken(),
                      width=4, instruction_cache=cache)
        self.reg_file['pc'] = 0

        fetch.tick()
        self.assertEqual(self.decode.log, [], 'Fetch must wait for the cache')
        self.assertIsNotNone(fetch.pending_fetch)
        self.assertEqual(self.reg_file['pc'], 0)

        for _ in range(60):
            fetch.tick()
            if len(self.decode.log) == len(PROGRAM):
                break

        self.assertEqual([food.pc for food in self.decode.log],
                         [0, 4, 8, 12, 16])

    def test_cached_fetch_waits_while_cache_is_busy(self):
        memory = SparseMemory()
        write_program(memory, PROGRAM)
        cache = FakeInstructionCache(memory)
        cache.blocked = True
        fetch = Fetch(self.reg_file, memory, self.decode, NeverTaken(),
                      width=1, instruction_cache=cache)
        self.reg_file['pc'] = 0

        fetch.tick()
        self.assertEqual(self.decode.log, [])
        self.assertIsNone(fetch.pending_fetch)
        self.assertEqual(self.reg_file['pc'], 0)

        cache.blocked = False
        fetch.tick()
        self.assertEqual([food.pc for food in self.decode.log], [0])

    def test_flush_discards_pending_cache_request(self):
        memory = SparseMemory()
        write_program(memory, PROGRAM)
        cache = FakeInstructionCache(memory, latency=2)
        fetch = Fetch(self.reg_file, memory, self.decode, NeverTaken(),
                      width=1, instruction_cache=cache)
        self.reg_file['pc'] = 0

        fetch.tick()
        self.assertIsNotNone(fetch.pending_fetch)
        fetch.flush()
        self.assertFalse(fetch.pending_fetch_valid)

        for _ in range(40):
            fetch.tick()
            if self.decode.log:
                break

        self.assertEqual([food.pc for food in self.decode.log], [0])
        self.assertEqual(cache.requested, [0, 0],
                         'The discarded word must be requested again')
        self.assertEqual(self.reg_file['pc'], 4)


class MultiRequestCache:
    """Instruction cache double that tracks several outstanding requests.

    Args:
        memory: Memory the cache reads instruction words from.
        latency: Number of extra polls before a request completes.
        line_size_bytes: Line size reported to the Fetch unit, or None.
    """

    def __init__(self, memory, latency=0, line_size_bytes=None):
        self.memory = memory
        self.latency = latency
        self.line_size_bytes = line_size_bytes
        self.pending = {}
        self.requested = []
        self.prefetched = []
        self.reads = []

    def request(self, request):
        if request.uid in self.pending:
            return False
        self.pending[request.uid] = self.latency
        # Demand fetches identify themselves with plain integers; only the
        # prefetch requests carry a RequestId that names their kind.
        if getattr(request.uid, 'kind', None) != 'prefetch':
            self.requested.append(request.address)
        return True

    def complete(self, request):
        remaining = self.pending.get(request.uid)
        if remaining is None:
            return False
        if remaining > 0:
            self.pending[request.uid] = remaining - 1
            return False
        del self.pending[request.uid]
        return True

    def read(self, address, size=4):
        self.reads.append(address)
        return self.memory.read(address, size)

    def prefetch(self, address):
        request = CacheRequest(RequestId('prefetch', address, 'prefetch'),
                               address)
        if not self.request(request):
            return None
        self.prefetched.append(address)
        return request


class TestFetchCachePipelining(unittest.TestCase):

    def setUp(self):
        self.reg_file = RegisterFile(32, gpr_prefix='x')
        self.decode = DecodeStub()
        self.memory = SparseMemory()
        write_program(self.memory, PROGRAM)
        self.reg_file['pc'] = 0

    def make_fetch(self, cache, outstanding=1, prefetch=False, width=4):
        return Fetch(self.reg_file, self.memory, self.decode, NeverTaken(),
                     width=width, instruction_cache=cache,
                     outstanding_requests=outstanding,
                     prefetch_next_line=prefetch)

    def test_multiple_outstanding_requests(self):
        cache = MultiRequestCache(self.memory)
        fetch = self.make_fetch(cache, outstanding=4)
        fetch.tick()

        self.assertEqual(cache.requested[:4], [0, 4, 8, 12])
        self.assertEqual([food.pc for food in self.decode.log], [0, 4, 8, 12])
        self.assertEqual(len(fetch.pending_fetches), 3,
                         'Fetch keeps the request queue full')

    def test_outstanding_requests_still_wait_for_the_cache(self):
        cache = MultiRequestCache(self.memory, latency=2)
        fetch = self.make_fetch(cache, outstanding=4)
        fetch.tick()

        self.assertEqual(self.decode.log, [])
        self.assertEqual(len(fetch.pending_fetches), 4)

        for _ in range(20):
            fetch.tick()
            if len(self.decode.log) == len(PROGRAM):
                break
        self.assertEqual([food.pc for food in self.decode.log],
                         [0, 4, 8, 12, 16])

    def test_prefetch_next_line(self):
        cache = MultiRequestCache(self.memory, line_size_bytes=8)
        fetch = self.make_fetch(cache, prefetch=True)
        fetch.tick()

        self.assertEqual(cache.requested, [0, 4, 8, 12])
        self.assertEqual(cache.prefetched, [8, 16])

    def test_prefetch_disabled_by_default(self):
        cache = MultiRequestCache(self.memory, line_size_bytes=8)
        fetch = self.make_fetch(cache)
        fetch.tick()

        self.assertEqual(cache.prefetched, [])

    def test_redirect_discards_outstanding_requests(self):
        program = [encode_b(1, 2, 8, 0),   # 0x00 beq x1, x2, +8
                   encode_i(5, 0, 1, 0),   # 0x04 not taken path
                   encode_i(6, 0, 2, 0),   # 0x08 taken path
                   EBREAK_WORD]            # 0x0c
        write_program(self.memory, program)
        cache = MultiRequestCache(self.memory)
        fetch = Fetch(self.reg_file, self.memory, self.decode,
                      AlwaysTaken(), width=1, instruction_cache=cache,
                      outstanding_requests=4)
        fetch.tick()

        self.assertEqual(self.decode.log[0].pc, 0)
        self.assertEqual([request.address for request in fetch.discarded_fetches],
                         [4, 8, 12])
        self.assertEqual(len(fetch.pending_fetches), 0)

        fetch.tick()
        self.assertEqual(self.decode.log[1].pc, 8)


if __name__ == '__main__':
    unittest.main()
