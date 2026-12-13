import unittest

from procsim.backend.instructions.vector.integer import VectorInteger
from procsim.backend.instructions.vector.load import VectorLoad
from procsim.backend.instructions.vector.store import VectorStore
from procsim.backend.instructions.vector.vector import Vector
from procsim.backend.vector_unit import VectorUnit
from procsim.isa.opcode import Opcode


class TestVectorInteger(unittest.TestCase):

    def test_add_vv(self):
        instruction = VectorInteger('ROB0', Opcode.VADD_VV, (1, 2, 3, 4),
                                    (10, 20, 30, 40), 4)
        result = instruction.execute()
        self.assertEqual(result.value, (11, 22, 33, 44))

    def test_add_vx_and_vi(self):
        instruction = VectorInteger('ROB0', Opcode.VADD_VX, (1, 2, 3, 4), 10, 4)
        self.assertEqual(instruction.execute().value, (11, 12, 13, 14))

        instruction = VectorInteger('ROB1', Opcode.VADD_VI, (1, 2, 3, 4), 7, 4)
        self.assertEqual(instruction.execute().value, (8, 9, 10, 11))

    def test_vmv_v_i(self):
        instruction = VectorInteger('ROB0', Opcode.VMV_V_I, None, 9, 4)
        self.assertEqual(instruction.execute().value, (9, 9, 9, 9))

    def test_vector_base_is_dispatch_capability(self):
        instructions = (
            VectorInteger('ROB0', Opcode.VADD_VV, (1, 2, 3, 4),
                          (10, 20, 30, 40), 4),
            VectorLoad('ROB1', 0, vl=4),
            VectorStore('ROB2', 0, (1, 2, 3, 4), vl=4),
        )
        for instruction in instructions:
            self.assertIsInstance(instruction, Vector)
            self.assertEqual(instruction.vl, 4)
        self.assertEqual(VectorUnit(None).capability(), Vector)


if __name__ == '__main__':
    unittest.main()
