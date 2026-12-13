import unittest

from procsim.branch.static.never_taken import NeverTaken
from procsim.core.clock import Clock
from procsim.cpu.cache import CacheRequest, L1Cache, SetAssociativeCache
from procsim.cpu.register_file import RegisterFile
from procsim.frontend.fetch import Fetch
from procsim.isa.decoder import decode_instruction
from procsim.memory.sparse import SparseMemory
from test.frontend.utils import (EBREAK_WORD, DecodeStub, encode_i, encode_r,
                                 write_program)


class FakeAXI:
    access_size_bytes = 8


class ImmediateLowerMemory:
    def __init__(self, auto_complete=True):
        self.axi = FakeAXI()
        self.requests = []
        self.sizes = []
        self.completed = set()
        self.completed_beats = set()
        self.auto_complete = auto_complete

    def request(self, instruction, size_bytes=None):
        self.requests.append(instruction)
        self.sizes.append(size_bytes)
        if self.auto_complete:
            self.completed.add(instruction.uid)
        return True

    def beat_complete(self, instruction, address):
        return (instruction.uid in self.completed
                or (instruction.uid, address) in self.completed_beats)

    def complete(self, instruction):
        if instruction.uid not in self.completed:
            return False
        self.completed.remove(instruction.uid)
        return True

    def finish_beat(self, instruction, address):
        self.completed_beats.add((instruction.uid, address))

    def finish(self, instruction):
        self.completed.add(instruction.uid)


class TestSetAssociativeCache(unittest.TestCase):
    def test_lru_and_mru_replacement(self):
        for policy, expected_way in [('lru', 1), ('mru', 0)]:
            config = cache_config(size_bytes=32, line_size_bytes=16,
                                  associativity=2, replacement_policy=policy)
            cache = SetAssociativeCache(config, 4)
            first = cache.install(0, 0, [1, 2, 3, 4])
            cache.install(4, 1, [5, 6, 7, 8])
            cache.touch(first)
            self.assertEqual(cache.select_victim(8).way, expected_way)


class TestL1Cache(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    def make_cache(self, backing, config=None, read_only=False,
                   auto_complete=True):
        if config is None:
            config = cache_config(size_bytes=32, line_size_bytes=16, associativity=1)
        lower = ImmediateLowerMemory(auto_complete=auto_complete)
        cache = L1Cache('test', config, backing, lower, self.clock, read_only=read_only)
        self.clock.register(cache)
        return cache, lower

    def perform(self, cache, request):
        self.assertTrue(cache.request(request))
        for _ in range(20):
            if cache.complete(request):
                return
            self.clock.tick()
        self.fail('cache request did not complete')

    def test_dirty_writeback_and_refill(self):
        backing = SparseMemory()
        for word in range(16):
            backing.write(word * 4, word, 4)
        cache, lower = self.make_cache(backing)

        self.perform(cache, CacheRequest('store-0', 0, True))
        cache.write(0, 10, 4)
        self.perform(cache, CacheRequest('store-16', 16, True))
        cache.write(16, 20, 4)

        self.assertEqual(cache.n_misses, 2)
        self.assertEqual(cache.n_writebacks, 0)

        # A third line maps to the same set as line 0 and evicts it while dirty.
        self.perform(cache, CacheRequest('store-32', 32, True))
        self.assertEqual(cache.n_misses, 3)
        self.assertEqual(cache.n_writebacks, 1)
        self.assertEqual([request.address for request in lower.requests],
                         [0, 16, 0, 32])
        self.assertEqual([request.is_write for request in lower.requests],
                         [False, False, True, False])

        self.perform(cache, CacheRequest('load-0', 0))
        self.assertEqual(cache.read(0, 4), 10)
        self.assertEqual(backing.read(0, 4), 10)

    def test_mshr_parallel_merge_critical_beat_and_hit_under_miss(self):
        backing = SparseMemory()
        config = cache_config(size_bytes=64, line_size_bytes=16,
                              associativity=1, mshr_entries=2)
        cache, lower = self.make_cache(backing, config=config,
                                       auto_complete=False)
        cache.cache.install(48, 0, [12, 13, 14, 15])
        first = CacheRequest('first', 4)
        second = CacheRequest('second', 20)
        merged = CacheRequest('merged', 8)
        for request in (first, second, merged):
            self.assertTrue(cache.request(request))
        self.assertEqual(cache.mshr_occupancy, 2)
        self.assertEqual(cache.n_mshr_merges, 1)
        self.clock.tick()
        self.assertEqual(len(lower.requests), 2)
        self.assertTrue(all(request.burst_type == 'WRAP'
                            for request in lower.requests))

        hit = CacheRequest('hit', 48)
        self.assertTrue(cache.request(hit))
        self.assertTrue(cache.complete(hit))
        first_fill = lower.requests[0]
        lower.finish_beat(first_fill, 4)
        self.clock.tick()
        self.assertTrue(cache.complete(first))
        self.assertFalse(cache.complete(second))
        self.assertFalse(cache.complete(merged))

        lower.finish_beat(first_fill, 8)
        self.clock.tick()
        self.assertTrue(cache.complete(merged))
        lower.finish(first_fill)
        self.clock.tick()
        self.assertEqual(cache.mshr_occupancy, 1)

        second_fill = lower.requests[1]
        lower.finish(second_fill)
        self.clock.tick()
        self.assertTrue(cache.complete(second))
        self.assertEqual(cache.mshr_occupancy, 0)
        self.assertEqual(cache.max_mshr_occupancy, 2)

    def test_mshr_does_not_reuse_reserved_victim_way(self):
        backing = SparseMemory()
        config = cache_config(size_bytes=32, line_size_bytes=16,
                              associativity=1, mshr_entries=2)
        cache, lower = self.make_cache(backing, config=config,
                                       auto_complete=False)
        first = CacheRequest('first', 0)
        second = CacheRequest('second', 32)
        cache.request(first)
        cache.request(second)
        self.clock.tick()
        self.assertEqual(len(lower.requests), 1)
        self.assertEqual(cache.mshr_occupancy, 1)
        self.assertGreater(cache.n_mshr_blocked, 0)

        lower.finish(lower.requests[0])
        for _ in range(2):
            self.clock.tick()
        self.assertEqual(len(lower.requests), 2)
        self.assertEqual(lower.requests[1].address, 32)
        self.assertEqual(cache.mshr_occupancy, 1)

    def test_cached_fetch_and_partial_line(self):
        words = [encode_i(1, 0, 5, 0),
                 encode_i(2, 1, 1, 0),
                 encode_r(3, 1, 2, 0),
                 EBREAK_WORD]
        memory = SparseMemory()
        write_program(memory, words)
        config = cache_config(size_bytes=64, line_size_bytes=32, associativity=1)
        cache, lower = self.make_cache(memory, config=config, read_only=True)
        decode = DecodeStub()
        fetch = Fetch(RegisterFile(32, gpr_prefix='x'), memory, decode,
                      NeverTaken(), instruction_cache=cache)
        self.clock.register(fetch)

        for _ in range(40):
            self.clock.tick()
            if len(decode.log) == len(words):
                break

        expected = [str(decode_instruction(word, 4 * index))
                    for index, word in enumerate(words)]
        self.assertEqual([food.instruction_str for food in decode.log],
                         expected)
        self.assertEqual(cache.n_misses, 1)
        self.assertEqual(cache.n_hits, len(words) - 1)
        self.assertEqual(lower.sizes, [32])


def cache_config(size_bytes, line_size_bytes, associativity,
                 replacement_policy='lru', mshr_entries=1):
    return {
        'size_bytes': size_bytes,
        'line_size_bytes': line_size_bytes,
        'associativity': associativity,
        'access_latency_cycles': 0,
        'mshr_entries': mshr_entries,
        'replacement_policy': replacement_policy,
        'write_policy': 'write_back',
    }


if __name__ == '__main__':
    unittest.main()
