import unittest

from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import Opcode
from procsim.isa.vector import VectorState


class TestVectorDecode(unittest.TestCase):

    def test_decode_vector_alu(self):
        instruction = decode_instruction(0x021101d7)
        self.assertEqual(instruction.op, Opcode.VADD_VV)
        self.assertEqual(instruction.rd, 'v3')
        self.assertEqual(instruction.rs2, 'v1')
        self.assertEqual(instruction.rs1, 'v2')

    def test_decode_vector_load_and_store(self):
        load = decode_instruction(0x02056087)
        self.assertEqual(load.op, Opcode.VLE32_V)
        self.assertEqual(load.rd, 'v1')
        self.assertEqual(load.rs1, 'x10')

        store = decode_instruction(0x020761a7)
        self.assertEqual(store.op, Opcode.VSE32_V)
        self.assertEqual(store.rs2, 'v3')
        self.assertEqual(store.rs1, 'x14')

    def test_decode_vsetivli(self):
        instruction = decode_instruction(0xcd0272d7)
        self.assertEqual(instruction.op, Opcode.VSETIVLI)
        self.assertEqual(instruction.rd, 'x5')
        self.assertEqual(instruction.imm, 4)
        self.assertEqual(instruction.vtype, 0xd0)

    def test_vector_state_e32_m1(self):
        state = VectorState()
        self.assertEqual(state.configure(0xd0, 4), 4)
        self.assertEqual(state.configure(0xd0, 99), 4)
        with self.assertRaises(ValueError):
            state.configure(0xc0, 4)
        with self.assertRaises(ValueError):
            state.configure(0xd1, 4)


if __name__ == '__main__':
    unittest.main()
