import unittest

from procsim.backend.instructions.vector.integer import VectorInteger
from procsim.backend.instructions.vector.load import VectorLoad
from procsim.backend.instructions.vector.store import VectorStore
from procsim.backend.instructions.instruction import Instruction
from procsim.backend.units.vector_unit import VectorUnit
from procsim.isa.opcode import Opcode
from procsim.isa.vector import VectorValue


class TestVectorInteger(unittest.TestCase):

    def test_add_vv(self):
        instruction = VectorInteger('ROB0', Opcode.VADD_VV,
                                    VectorValue((1, 2, 3, 4)),
                                    VectorValue((10, 20, 30, 40)), 4)
        result = instruction.execute()
        self.assertEqual(result.value, VectorValue((11, 22, 33, 44)))

    def test_add_vx_and_vi(self):
        instruction = VectorInteger('ROB0', Opcode.VADD_VX,
                                    VectorValue((1, 2, 3, 4)), 10, 4)
        self.assertEqual(instruction.execute().value,
                         VectorValue((11, 12, 13, 14)))

        instruction = VectorInteger('ROB1', Opcode.VADD_VI,
                                    VectorValue((1, 2, 3, 4)), 7, 4)
        self.assertEqual(instruction.execute().value,
                         VectorValue((8, 9, 10, 11)))

    def test_vmv_v_i(self):
        instruction = VectorInteger('ROB0', Opcode.VMV_V_I, None, 9, 4)
        self.assertEqual(instruction.execute().value,
                         VectorValue((9, 9, 9, 9)))

    def test_vector_base_is_dispatch_capability(self):
        # VectorInteger is the dispatch capability of VectorUnit; the memory
        # vector ops go through the LoadStoreQueue instead of the RS.
        instruction = VectorInteger('ROB0', Opcode.VADD_VV,
                                    VectorValue((1, 2, 3, 4)),
                                    VectorValue((10, 20, 30, 40)), 4)
        self.assertIsInstance(instruction, Instruction)
        self.assertEqual(VectorUnit(None).capability(), VectorInteger)
        for mem_instruction in (VectorLoad('ROB1', 0, vl=4),
                                VectorStore('ROB2', 0, VectorValue((1, 2, 3, 4)),
                                            vl=4)):
            self.assertEqual(mem_instruction.vl, 4)


if __name__ == '__main__':
    unittest.main()
