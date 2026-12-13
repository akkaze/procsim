import unittest
from unittest.mock import patch

import procsim.memory.main_memory
from procsim.memory.sparse import ADDRESS_SPACE_BYTES, SparseMemory
from procsim.memory.main_memory import MainMemory


class TestSparseMemory(unittest.TestCase):

    def test_size_validation_and_length(self):
        for size in (0, -1, ADDRESS_SPACE_BYTES + 1):
            with self.assertRaises(ValueError):
                SparseMemory(size)
        self.assertEqual(len(SparseMemory()), ADDRESS_SPACE_BYTES)
        self.assertEqual(len(SparseMemory(16)), 16)

    def test_unwritten_bytes_read_as_zero(self):
        memory = SparseMemory(16)
        self.assertEqual(memory[0], 0)
        self.assertEqual(memory[15], 0)
        self.assertEqual(memory.read(0, 4), 0)
        self.assertEqual(memory.read(9, 7), 0)
        # Nothing was written, so the backing dict stays empty.
        self.assertEqual(memory.memory, {})

    def test_written_zero_bytes_are_not_retained(self):
        memory = SparseMemory(16)
        memory[3] = 0xff
        self.assertEqual(memory.memory, {3: 0xff})
        memory[3] = 0
        self.assertEqual(memory.memory, {})

        memory.write(4, 0x00ff0000, 4)
        self.assertEqual(memory.memory, {6: 0xff})

    def test_little_endian_read_and_write(self):
        memory = SparseMemory(16)
        memory.write(0, 0x12345678, 4)
        self.assertEqual(memory.memory, {0: 0x78, 1: 0x56, 2: 0x34, 3: 0x12})
        self.assertEqual(memory.read(0, 4), 0x12345678)
        self.assertEqual(memory.read(0, 1), 0x78)
        self.assertEqual(memory.read(3, 1), 0x12)

        memory.write(0, 0xab, 1)
        self.assertEqual(memory.read(0, 1), 0xab)
        self.assertEqual(memory.read(1, 3), 0x123456)

    def test_reads_spanning_written_regions(self):
        memory = SparseMemory(32)
        memory.write(4, 0x00112233, 4)
        memory.write(8, 0xaabbccdd, 4)
        self.assertEqual(memory.read(4, 8), 0x00112233 | (0xaabbccdd << 32))
        self.assertEqual(memory.read(6, 4), 0xccdd0011)

        # An unaligned write only touches its own bytes.
        memory.write(6, 0x1234, 2)
        self.assertEqual(memory.read(4, 8), 0x12342233 | (0xaabbccdd << 32))
        self.assertEqual(memory.memory[4], 0x33)
        self.assertEqual(memory.memory[5], 0x22)
        self.assertEqual(memory.memory[6], 0x34)
        self.assertEqual(memory.memory[7], 0x12)

    def test_reads_crossing_a_sparse_gap(self):
        memory = SparseMemory(64)
        memory.write(0, 0xffffffff, 4)
        memory.write(12, 0xeeeeeeee, 4)
        self.assertEqual(memory.read(0, 16), 0xffffffff | (0xeeeeeeee << 96))
        self.assertEqual(memory.read(4, 8), 0)

    def test_address_boundaries(self):
        memory = SparseMemory(16)
        memory.write(12, 0x11223344, 4)
        self.assertEqual(memory.read(12, 4), 0x11223344)
        for address, size in ((13, 4), (16, 1), (17, 1), (-1, 1), (-4, 4)):
            with self.assertRaises(IndexError):
                memory.read(address, size)
        for address in (16, 17, -1):
            with self.assertRaises(IndexError):
                memory[address]
            with self.assertRaises(IndexError):
                memory[address] = 1
        with self.assertRaises(IndexError):
            memory.write(15, 1, 2)

    def test_full_address_space_boundaries(self):
        memory = SparseMemory()
        last = ADDRESS_SPACE_BYTES - 1
        memory[last] = 0x5a
        self.assertEqual(memory.read(last, 1), 0x5a)
        memory.write(ADDRESS_SPACE_BYTES - 4, 0xdeadbeef, 4)
        self.assertEqual(memory.read(ADDRESS_SPACE_BYTES - 4, 4), 0xdeadbeef)
        with self.assertRaises(IndexError):
            memory[ADDRESS_SPACE_BYTES]
        with self.assertRaises(IndexError):
            memory.read(ADDRESS_SPACE_BYTES - 3, 4)

    def test_type_and_value_validation(self):
        memory = SparseMemory(16)
        for bad in ('0', None, 1.5):
            with self.assertRaises(TypeError):
                memory[bad]
            with self.assertRaises(TypeError):
                memory[bad] = 1
        with self.assertRaises(TypeError):
            memory.read(0, '4')
        with self.assertRaises(TypeError):
            memory.write(0, '1', 4)
        for bad_size in (0, -1):
            with self.assertRaises(ValueError):
                memory.read(0, bad_size)
            with self.assertRaises(ValueError):
                memory.write(0, 0, bad_size)
        for bad_value in (-1, 256):
            with self.assertRaises(ValueError):
                memory[0] = bad_value
        with self.assertRaises(ValueError):
            memory.write(0, 0x10000, 2)


class FakeRamulator:
    def __init__(self, config, memory):
        self.config = config
        self.owner = memory
        self.calls = []
        self.n_ticks = 0
        self.triggers = 0
        self.finalized = False
        self.stats = {'simulation': 'fake'}
        self.accept = True

    def send(self, uid, address, is_write, size_bytes):
        if not self.accept:
            return False
        self.calls.append((uid, address, is_write, size_bytes))
        return True

    def operate(self):
        self.n_ticks += 1

    def trigger(self):
        self.triggers += 1

    def finalize(self):
        self.finalized = True


class FakeAXI:
    def __init__(self):
        self.memory = None
        self.completed = []

    def connect(self, memory):
        self.memory = memory

    def dram_complete(self, burst_id):
        self.completed.append(burst_id)


class TestMainMemory(unittest.TestCase):

    def make_memory(self, size=64):
        with patch.object(procsim.memory.main_memory, 'Ramulator2', FakeRamulator):
            memory = MainMemory(SparseMemory(size), {'frequency_mhz': 1200.48})
        return memory

    def test_transparent_data_memory_delegation(self):
        memory = self.make_memory()
        self.assertEqual(len(memory), 64)
        memory[5] = 0x42
        self.assertEqual(memory[5], 0x42)
        self.assertEqual(memory.memory, {5: 0x42})

        memory.write(8, 0x12345678, 4)
        self.assertEqual(memory.read(8, 4), 0x12345678)
        self.assertEqual(memory.data_memory.memory[8], 0x78)

    def test_instructions_and_data_share_one_address_space(self):
        memory = self.make_memory(8192)
        instruction = 0x00a00093
        memory.write(0x1000, instruction, 4)
        # A load from the same address observes the instruction bytes.
        self.assertEqual(memory.read(0x1000, 4), instruction)
        memory.write(0x1000 + 4, 0xcafe, 2)
        self.assertEqual(memory.read(0x1004, 2), 0xcafe)
        self.assertEqual(memory.read(0x1000, 4), instruction)

    def test_ramulator_is_constructed_with_config_and_owner(self):
        memory = self.make_memory()
        self.assertIsInstance(memory.ramulator, FakeRamulator)
        self.assertIs(memory.ramulator.owner, memory)
        self.assertEqual(memory.ramulator.config, {'frequency_mhz': 1200.48})

    def test_axi_connection(self):
        memory = self.make_memory()
        axi = FakeAXI()
        memory.connect(axi)
        self.assertIs(memory.axi, axi)
        self.assertIs(axi.memory, memory)

    def test_send_and_dram_complete_delegation(self):
        memory = self.make_memory()
        axi = FakeAXI()
        memory.connect(axi)

        self.assertTrue(memory.send(3, 16, False, 8))
        self.assertEqual(memory.ramulator.calls, [(3, 16, False, 8)])

        memory.ramulator.accept = False
        self.assertFalse(memory.send(4, 24, True, 32))
        self.assertEqual(memory.ramulator.calls, [(3, 16, False, 8)])

        memory.dram_complete(3)
        self.assertEqual(axi.completed, [3])

    def test_cycle_stepping_delegation(self):
        memory = self.make_memory()
        memory.operate()
        self.assertEqual(memory.ramulator.n_ticks, 1)
        memory.tick()
        self.assertEqual(memory.ramulator.n_ticks, 2)
        self.assertEqual(memory.ramulator.triggers, 1)
        memory.finalize()
        self.assertTrue(memory.ramulator.finalized)
        self.assertEqual(memory.stats, {'simulation': 'fake'})


if __name__ == '__main__':
    unittest.main()
