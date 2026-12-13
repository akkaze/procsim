import unittest

from procsim.cpu.vector_register import VectorRegister
from procsim.cpu.vector_register_file import VectorRegisterFile


class TestVectorRegister(unittest.TestCase):

    def test_stores_complete_vector_and_checks_lane_count(self):
        register = VectorRegister()
        self.assertEqual(register.read(), (0, 0, 0, 0))
        register.write((1, 2, 3, 4))
        self.assertEqual(register.read(), (1, 2, 3, 4))
        with self.assertRaises(ValueError):
            register.write((1, 2))
        with self.assertRaises(ValueError):
            VectorRegister((1, 2, 3))


class TestVectorRegisterFile(unittest.TestCase):

    def test_contains_only_vector_registers(self):
        register_file = VectorRegisterFile()
        self.assertEqual(len(register_file), 32)
        self.assertEqual(register_file['v31'], (0, 0, 0, 0))
        with self.assertRaises(KeyError):
            register_file['x0']
        with self.assertRaises(KeyError):
            register_file['pc']

    def test_independent_bank_port_arbitration(self):
        register_file = VectorRegisterFile(n_banks=1, read_ports=1,
                                           write_ports=1)
        self.assertIsNone(register_file.request_read(['v0', 'v1']))
        self.assertEqual(register_file.request_read(['v0']),
                         {'v0': (0, 0, 0, 0)})
        self.assertTrue(register_file.request_write('v0', (1, 2, 3, 4)))
        self.assertFalse(register_file.request_write('v1', (4, 3, 2, 1)))
        self.assertEqual(register_file.n_read_denied, 1)
        self.assertEqual(register_file.n_write_denied, 1)

        register_file.trigger()
        self.assertTrue(register_file.request_write('v1', (4, 3, 2, 1)))
        self.assertEqual(register_file['v0'], (1, 2, 3, 4))
        self.assertEqual(register_file['v1'], (4, 3, 2, 1))


if __name__ == '__main__':
    unittest.main()
