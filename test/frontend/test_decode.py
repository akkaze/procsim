import unittest

from procsim.branch.branch_info import BranchInfo
from procsim.frontend.decode import Decode
from procsim.frontend.instruction import FetchedInstruction
from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import Opcode
from test.frontend.utils import (EBREAK_WORD, ECALL_WORD, FENCE_WORD,
                                  ReorderBufferStub, encode_b, encode_i,
                                  encode_j, encode_r, encode_s, encode_u)


def food(word, pc=0):
    """Build a fetched instruction record for the given instruction word."""
    return FetchedInstruction(pc=pc, instruction_word=word)


class TestDecodeInstruction(unittest.TestCase):
    """Test decoding RV32IM instruction words into RiscvInstructions."""

    def check(self, word, op, pc=0, rd=None, rs1=None, rs2=None, imm=0):
        instruction = decode_instruction(word, pc)
        self.assertEqual(instruction.op,
                         Opcode[op.upper().replace('.', '_')])
        self.assertEqual(instruction.pc, pc)
        self.assertEqual(instruction.rd, None if rd is None else 'x%d' % rd)
        self.assertEqual(instruction.rs1, None if rs1 is None else 'x%d' % rs1)
        self.assertEqual(instruction.rs2, None if rs2 is None else 'x%d' % rs2)
        self.assertEqual(instruction.imm, imm)
        self.assertEqual(instruction.raw, word)
        self.assertIsNone(instruction.branch_info)
        return instruction

    def test_r_type(self):
        cases = [(0, 0, 'add'), (0, 0x20, 'sub'), (1, 0, 'sll'),
                 (2, 0, 'slt'), (3, 0, 'sltu'), (4, 0, 'xor'),
                 (5, 0, 'srl'), (5, 0x20, 'sra'), (6, 0, 'or'), (7, 0, 'and')]
        for funct3, funct7, op in cases:
            with self.subTest(op=op):
                self.check(encode_r(3, 4, 5, funct3, funct7), op,
                           rd=3, rs1=4, rs2=5)
        # Golden encodings from the RISC-V specification.
        self.check(0x005201b3, 'add', rd=3, rs1=4, rs2=5)
        self.check(0x405201b3, 'sub', rd=3, rs1=4, rs2=5)

    def test_i_type_alu(self):
        cases = [(0, 'addi'), (2, 'slti'), (3, 'sltiu'),
                 (4, 'xori'), (6, 'ori'), (7, 'andi')]
        for funct3, op in cases:
            for imm in (0, 5, 0x7ff, -1, -2048):
                with self.subTest(op=op, imm=imm):
                    self.check(encode_i(3, 4, imm, funct3), op,
                               rd=3, rs1=4, imm=imm)
        self.check(0x00500093, 'addi', rd=1, rs1=0, imm=5)

    def test_shift_immediates(self):
        cases = [(1, 0, 'slli'), (5, 0, 'srli'), (5, 0x20, 'srai')]
        for funct3, funct7, op in cases:
            for shamt in (0, 1, 31):
                with self.subTest(op=op, shamt=shamt):
                    word = encode_i(3, 4, (funct7 << 5) | shamt, funct3)
                    instruction = self.check(word, op, rd=3, rs1=4,
                                             imm=shamt)
                    # The shift amount is an immediate, not a second source.
                    self.assertIsNone(instruction.rs2)

    def test_loads(self):
        cases = [(0, 'lb'), (1, 'lh'), (2, 'lw'), (4, 'lbu'), (5, 'lhu')]
        for funct3, op in cases:
            for imm in (0, 8, -4):
                with self.subTest(op=op, imm=imm):
                    self.check(encode_i(5, 6, imm, funct3, 0x03), op,
                               rd=5, rs1=6, imm=imm)
        self.check(0x00832283, 'lw', rd=5, rs1=6, imm=8)

    def test_stores(self):
        for funct3, op in [(0, 'sb'), (1, 'sh'), (2, 'sw')]:
            for imm in (0, 8, -8):
                with self.subTest(op=op, imm=imm):
                    self.check(encode_s(6, 5, imm, funct3), op,
                               rs1=6, rs2=5, imm=imm)
        self.check(0x00532423, 'sw', rs1=6, rs2=5, imm=8)

    def test_conditional_branches(self):
        cases = [(0, 'beq'), (1, 'bne'), (4, 'blt'),
                 (5, 'bge'), (6, 'bltu'), (7, 'bgeu')]
        for funct3, op in cases:
            for imm in (8, -8, 4, -4, 2048, -2048):
                with self.subTest(op=op, imm=imm):
                    self.check(encode_b(1, 2, imm, funct3), op,
                               rs1=1, rs2=2, imm=imm)
        self.check(0x00208463, 'beq', rs1=1, rs2=2, imm=8)

    def test_jal(self):
        for imm in (0, 8, -8, 2048, -2048):
            with self.subTest(imm=imm):
                self.check(encode_j(1, imm), 'jal', rd=1, imm=imm)
        self.check(0x008000ef, 'jal', rd=1, imm=8)
        # jal without a link register.
        self.check(encode_j(0, 12), 'jal', rd=0, imm=12)

    def test_jalr(self):
        for imm in (0, 4, -4):
            with self.subTest(imm=imm):
                self.check(encode_i(1, 2, imm, 0, 0x67), 'jalr',
                           rd=1, rs1=2, imm=imm)

    def test_u_type(self):
        for opcode, op in [(0x37, 'lui'), (0x17, 'auipc')]:
            for imm in (0, 0x1000, 0x12345000, 0x80000000):
                with self.subTest(op=op, imm=imm):
                    instruction = self.check(encode_u(5, imm, opcode), op,
                                             rd=5, imm=imm)
                    self.assertIsNone(instruction.rs1)
                    self.assertIsNone(instruction.rs2)
        self.check(0x123452b7, 'lui', rd=5, imm=0x12345000)
        # auipc x5, 0x1000 puts 0x1000 in bits 31:12 of the immediate.
        self.check(0x01000297, 'auipc', rd=5, imm=0x01000000)

    def test_system(self):
        self.check(ECALL_WORD, 'ecall')
        self.check(EBREAK_WORD, 'ebreak')
        self.check(FENCE_WORD, 'fence')
        # Only funct3 == 0 selects a fence.
        self.check(encode_i(0, 0, 0x033, 0, 0x0f), 'fence')
        with self.assertRaises(ValueError):
            decode_instruction(encode_i(0, 0, 0, 1, 0x0f))

    def test_m_extension(self):
        operations = ('mul', 'mulh', 'mulhsu', 'mulhu',
                      'div', 'divu', 'rem', 'remu')
        for funct3, op in enumerate(operations):
            with self.subTest(op=op):
                self.check(encode_r(3, 4, 5, funct3, 1), op,
                           rd=3, rs1=4, rs2=5)
        self.check(0x023100b3, 'mul', rd=1, rs1=2, rs2=3)

    def test_zero_register(self):
        instruction = self.check(0x00000033, 'add',
                                 rd=0, rs1=0, rs2=0)
        self.assertEqual(str(instruction), 'add x0, x0, x0')
        self.check(0x00000013, 'addi', rd=0, rs1=0, imm=0)
        self.check(encode_i(0, 0, 4, 2, 0x03), 'lw',
                   rd=0, rs1=0, imm=4)

    def test_pc_is_recorded(self):
        instruction = self.check(encode_i(1, 2, 5, 0), 'addi', pc=0x1000,
                                 rd=1, rs1=2, imm=5)
        self.assertEqual(instruction.pc, 0x1000)

    def test_compressed_instructions_rejected(self):
        for word in (0x00000000, 0x00000001, 0x0000fffd):
            with self.subTest(word=word):
                with self.assertRaises(ValueError) as context:
                    decode_instruction(word)
                self.assertIn('compressed', str(context.exception))

    def test_illegal_instructions_rejected(self):
        illegal = [0x0000007f,                    # Unknown opcode.
                   encode_i(1, 2, 4, 1, 0x67),    # jalr funct3 != 0.
                   encode_i(3, 4, 0x403, 1),      # slli funct7 != 0.
                   encode_r(3, 4, 5, 0, funct7=2),
                   encode_i(1, 2, 0, 3, 0x03),    # Load funct3 3 is RV64 only.
                   encode_s(1, 2, 0, 3),          # Store funct3 3.
                   encode_b(1, 2, 0, 2)]          # Branch funct3 2.
        for word in illegal:
            with self.subTest(word='0x%08x' % word):
                with self.assertRaises(ValueError) as context:
                    decode_instruction(word)
                self.assertIn('illegal', str(context.exception))

    def test_illegal_message_includes_pc(self):
        with self.assertRaises(ValueError) as context:
            decode_instruction(0x0000007f, 0x1000)
        self.assertIn('0x00001000', str(context.exception))

    def test_word_must_be_32_bit_unsigned(self):
        for word in (-1, 0x100000000, 'add', None):
            with self.subTest(word=word):
                with self.assertRaises(ValueError):
                    decode_instruction(word)


class TestDecode(unittest.TestCase):
    """Test the Decode pipeline stage dispatches decoded instructions."""

    def setUp(self):
        self.rob = ReorderBufferStub()
        self.unit = Decode(self.rob, capacity=8, width=2)

    def test_operate_decodes_from_word(self):
        word = encode_i(1, 2, 5, 0)
        self.unit.feed(food(word))
        self.assertEqual(self.rob.log, [])

        # Fed food becomes the current state, then it is decoded and dispatched.
        self.unit.tick()
        self.unit.tick()

        self.assertEqual(len(self.rob.log), 1)
        instruction = self.rob.log[0]
        self.assertEqual(instruction.op, Opcode.ADDI)
        self.assertEqual(instruction.rd, 'x1')
        self.assertEqual(instruction.rs1, 'x2')
        self.assertEqual(instruction.imm, 5)
        self.assertEqual(instruction.raw, word)

    def test_pre_decoded_instruction_is_preferred(self):
        instruction = decode_instruction(encode_i(1, 2, 5, 0))
        self.unit.feed(FetchedInstruction(pc=0,
                                          instruction_word=0xffffffff,
                                          instruction=instruction))
        self.unit.tick()
        self.unit.tick()
        self.assertIs(self.rob.log[0], instruction)

    def test_branch_info_is_attached(self):
        branch_info = BranchInfo(True, 8, 4, 0)
        self.unit.feed(FetchedInstruction(pc=0,
                                          instruction_word=encode_b(1, 2, 8, 0),
                                          branch_info=branch_info))
        self.unit.tick()
        self.unit.tick()
        self.assertIs(self.rob.log[0].branch_info, branch_info)

    def test_width_limits_dispatch_per_cycle(self):
        words = [encode_i(i, 0, i, 0) for i in range(1, 6)]
        for pc, word in enumerate(words):
            self.unit.feed(food(word, 4 * pc))

        self.unit.tick()
        self.assertEqual(self.rob.log, [], 'Food is not visible until triggered')
        self.unit.tick()
        self.assertEqual(len(self.rob.log), 2)
        self.unit.tick()
        self.assertEqual(len(self.rob.log), 4)
        self.unit.tick()
        self.assertEqual(len(self.rob.log), 5)
        self.assertEqual([instruction.pc for instruction in self.rob.log],
                         [0, 4, 8, 12, 16])

    def test_delay(self):
        for delay in (1, 2, 5):
            with self.subTest(delay=delay):
                rob = ReorderBufferStub()
                unit = Decode(rob, depth=delay)
                unit.feed(food(encode_i(1, 2, 5, 0)))

                for _ in range(delay):
                    unit.tick()
                    self.assertEqual(rob.log, [],
                                     'Instruction dispatched before DELAY ticks')

                unit.tick()
                self.assertEqual(len(rob.log), 1)

    def test_stages_are_pipelined(self):
        """Stage count adds latency without reducing throughput."""
        rob = ReorderBufferStub()
        unit = Decode(rob, capacity=16, width=2, depth=3)
        words = [encode_i(i, 0, i, 0) for i in range(1, 7)]
        for pc, word in enumerate(words):
            unit.feed(food(word, 4 * pc))

        for _ in range(3):
            unit.tick()
        self.assertEqual(rob.log, [], 'Three decode stages add three cycles')

        unit.tick()
        self.assertEqual(len(rob.log), 2)
        unit.tick()
        self.assertEqual(len(rob.log), 4)
        unit.tick()
        self.assertEqual(len(rob.log), 6)

    def test_each_instruction_pays_the_full_depth(self):
        """A late instruction cannot skip stages that an earlier one occupies."""
        unit = Decode(self.rob, capacity=8, width=1, depth=2)
        unit.feed(food(encode_i(1, 0, 1, 0), 0))
        unit.tick()
        unit.tick()
        self.assertEqual(self.rob.log, [])

        # The second instruction joins the pipeline behind the first one.
        unit.feed(food(encode_i(2, 0, 2, 0), 8))
        unit.tick()
        self.assertEqual(len(self.rob.log), 1)
        unit.tick()
        self.assertEqual(len(self.rob.log), 1,
                         'Second instruction is still in the pipeline')
        unit.tick()
        self.assertEqual(len(self.rob.log), 2)

    def test_cycles_per_stage_sets_stage_period(self):
        """Stages advance every C cycles, so throughput drops to width/C."""
        unit = Decode(self.rob, capacity=16, width=2, depth=1,
                      stage_latency=2)
        self.assertEqual(unit.latency, 2)
        for pc in range(4):
            unit.feed(food(encode_i(pc + 1, 0, pc + 1, 0), 4 * pc))

        unit.tick()
        unit.tick()
        self.assertEqual(self.rob.log, [], 'A two-cycle stage needs two cycles')

        unit.tick()
        self.assertEqual(len(self.rob.log), 2)
        unit.tick()
        self.assertEqual(len(self.rob.log), 2,
                         'The next group leaves one stage period later')
        unit.tick()
        self.assertEqual(len(self.rob.log), 4)

    def test_reorder_buffer_full_blocks_dispatch(self):
        self.rob.is_full = True
        self.unit.feed(food(encode_i(1, 2, 5, 0)))
        for _ in range(3):
            self.unit.tick()

        self.assertEqual(self.rob.log, [])
        self.assertEqual(len(self.unit.future_queue), 1)

        self.rob.is_full = False
        self.unit.tick()
        self.assertEqual(len(self.rob.log), 1)

    def test_rejected_feed_is_retried(self):
        self.rob.accepts = False
        self.unit.feed(food(encode_i(1, 2, 5, 0)))
        self.unit.tick()
        self.unit.tick()

        self.assertEqual(self.rob.log, [])
        self.assertEqual(len(self.unit.current_queue), 1)
        self.assertEqual(len(self.unit.future_queue), 1)

        self.rob.accepts = True
        self.unit.tick()
        self.assertEqual(len(self.rob.log), 1)
        self.assertEqual(self.unit.future_queue, [])

    def test_capacity(self):
        unit = Decode(self.rob, capacity=3)
        self.assertFalse(unit.full())
        for pc in range(3):
            unit.feed(food(encode_i(1, 0, pc, 0), 4 * pc))
        self.assertTrue(unit.full())
        with self.assertRaises(AssertionError):
            unit.feed(food(encode_i(1, 0, 0, 0)))

        unit.tick()
        unit.tick()
        self.assertFalse(unit.full())
        self.assertEqual(len(self.rob.log), 3)

    def test_capacity_must_be_positive(self):
        with self.assertRaises(ValueError):
            Decode(self.rob, capacity=0)

    def test_flush(self):
        self.unit.feed(food(encode_i(1, 2, 5, 0)))
        self.unit.tick()
        self.unit.flush()

        self.assertEqual(self.unit.current_queue, [])
        self.assertEqual(self.unit.future_queue, [])
        self.assertEqual(self.rob.n_flush, 1, 'Decode must flush ReorderBuffer')
        self.assertFalse(self.unit.full())

        self.unit.tick()
        self.unit.tick()
        self.assertEqual(self.rob.log, [])


if __name__ == '__main__':
    unittest.main()
