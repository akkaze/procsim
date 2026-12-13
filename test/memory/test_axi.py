import unittest

from procsim.memory.axi import AXI4MemoryPort


class Request:
    def __init__(self, uid, address=0, is_write=False):
        self.uid = uid
        self.address = address
        self.is_write = is_write
        self.burst_type = 'INCR'


class FakeMemory:
    def __init__(self):
        self.calls = []

    def send(self, uid, address, is_write, size_bytes):
        self.calls.append((uid, address, is_write, size_bytes))
        return True


class TestAXI4Bursts(unittest.TestCase):
    def make_axi(self, max_burst_beats=16):
        axi = AXI4MemoryPort(axi_config(max_burst_beats), access_size_bytes=8)
        memory = FakeMemory()
        axi.connect(memory)
        return axi, memory

    def test_read_uses_one_four_beat_burst(self):
        axi, memory = self.make_axi()
        request = Request('read')

        self.assertTrue(axi.accept(request, size_bytes=32))
        self.assertEqual(axi.n_bursts, 1)
        self.assertEqual(axi.n_burst_beats, 4)
        self.assertEqual(axi.n_read_requests, 1)
        self.assertEqual(axi.n_read_bursts, 1)
        self.assertEqual(axi.n_read_beats, 4)
        self.assertEqual(axi.n_write_bursts, 0)
        self.assertEqual(axi.average_burst_length, 4)

        axi.operate()
        self.assertEqual(len(memory.calls), 1)
        burst_id, address, is_write, size_bytes = memory.calls[0]
        self.assertEqual((address, is_write, size_bytes), (0, False, 32))

        axi.dram_complete(burst_id)
        for _ in range(3):
            axi.operate()
            self.assertFalse(axi.complete(request.uid))
        axi.operate()
        self.assertTrue(axi.complete(request.uid))

    def test_write_streams_all_beats_before_sending_to_dram(self):
        axi, memory = self.make_axi()
        request = Request('write', is_write=True)
        self.assertTrue(axi.accept(request, size_bytes=32))
        self.assertEqual(axi.n_write_requests, 1)
        self.assertEqual(axi.n_write_bursts, 1)
        self.assertEqual(axi.n_write_beats, 4)
        burst = next(iter(axi.bursts.values()))

        for expected_beats in range(1, 4):
            axi.operate()
            self.assertEqual(burst['beats_sent'], expected_beats)
            self.assertEqual(memory.calls, [])

        axi.operate()
        self.assertEqual(burst['beats_sent'], 4)
        self.assertEqual(len(memory.calls), 1)
        burst_id = memory.calls[0][0]
        axi.dram_complete(burst_id)
        axi.operate()
        self.assertTrue(axi.complete(request.uid))

    def test_max_burst_length_splits_contiguous_request(self):
        axi, _ = self.make_axi(max_burst_beats=2)
        self.assertTrue(axi.accept(Request('read'), size_bytes=64))

        bursts = list(axi.bursts.values())
        self.assertEqual([burst['address'] for burst in bursts], [0, 16, 32, 48])
        self.assertEqual([burst['size_bytes'] for burst in bursts], [16, 16, 16, 16])
        self.assertEqual([burst['beats'] for burst in bursts], [2, 2, 2, 2])
        self.assertEqual(axi.n_accepted, 1)
        self.assertEqual(axi.n_bursts, 4)
        self.assertEqual(axi.average_burst_length, 2)

    def test_burst_does_not_cross_four_kib_boundary(self):
        axi, _ = self.make_axi()
        self.assertTrue(axi.accept(Request('read', address=4080), size_bytes=32))

        bursts = list(axi.bursts.values())
        self.assertEqual([burst['address'] for burst in bursts], [4080, 4096])
        self.assertEqual([burst['size_bytes'] for burst in bursts], [16, 16])
        self.assertEqual([burst['beats'] for burst in bursts], [2, 2])

    def test_wrap_starts_with_critical_beat_and_wraps_line(self):
        axi, memory = self.make_axi()
        request = Request('wrap', address=0x34)
        request.burst_type = 'WRAP'
        self.assertTrue(axi.accept(request, size_bytes=32))

        burst = next(iter(axi.bursts.values()))
        self.assertEqual(burst['burst_type'], 'WRAP')
        self.assertEqual(burst['address'], 0x30)
        self.assertEqual(burst['beat_addresses'], [0x30, 0x38, 0x20, 0x28])
        self.assertEqual(burst['axlen'], 3)
        self.assertEqual(burst['axsize'], 3)
        self.assertEqual(axi.n_wrap_bursts, 1)

        axi.operate()
        self.assertEqual(memory.calls[0][1:], (0x20, False, 32))
        burst_id = memory.calls[0][0]
        axi.dram_complete(burst_id)
        axi.operate()
        self.assertTrue(axi.beat_complete(request.uid, 0x34))
        self.assertFalse(axi.beat_complete(request.uid, 0x34, size_bytes=8))
        self.assertFalse(axi.beat_complete(request.uid, 0x20))
        axi.operate()
        self.assertTrue(axi.beat_complete(request.uid, 0x34, size_bytes=8))
        axi.operate()
        self.assertTrue(axi.beat_complete(request.uid, 0x20))
        axi.operate()
        self.assertTrue(axi.complete(request.uid))

    def test_wrap_rejects_unsupported_beat_count(self):
        axi, _ = self.make_axi()
        request = Request('invalid-wrap', address=0x30)
        request.burst_type = 'WRAP'
        with self.assertRaisesRegex(ValueError, '2, 4, 8, or 16'):
            axi.accept(request, size_bytes=256)

    def test_independent_contiguous_requests_are_not_merged(self):
        axi, _ = self.make_axi()
        self.assertTrue(axi.accept(Request('first', address=0), size_bytes=8))
        self.assertTrue(axi.accept(Request('second', address=1), size_bytes=8))

        self.assertEqual(axi.n_accepted, 2)
        self.assertEqual(axi.n_bursts, 2)
        self.assertEqual(axi.average_burst_length, 1)


def axi_config(max_burst_beats):
    return {
        'max_outstanding_requests': 16,
        'max_burst_beats': max_burst_beats,
        'request_latency_cycles': 0,
        'response_latency_cycles': 0,
        'address_width_bits': 64,
        'data_width_bits': 64,
    }


if __name__ == '__main__':
    unittest.main()
