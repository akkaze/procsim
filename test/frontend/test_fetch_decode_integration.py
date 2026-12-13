import unittest

from procsim.branch.static.never_taken import NeverTaken
from procsim.cpu.register_file import RegisterFile
from procsim.frontend.decode import Decode
from procsim.frontend.fetch import Fetch
from procsim.isa.decoder import decode_instruction
from procsim.memory.sparse import SparseMemory
from test.frontend.utils import (EBREAK_WORD, ReorderBufferStub, encode_i,
                                 encode_r, instruction_list_equal,
                                 write_program)

TEST_WORDS = [encode_i(1, 0, 5, 0),        # addi x1, x0, 5
              encode_i(2, 1, 1, 0),        # addi x2, x1, 1
              encode_i(2, 2, -5, 0),       # addi x2, x2, -5
              encode_r(1, 2, 3, 0),        # add x1, x2, x3
              EBREAK_WORD]                 # ebreak
TEST_PROGRAM = [decode_instruction(word, 4 * index)
                for index, word in enumerate(TEST_WORDS)]


class TestFetchDecodeIntegration(unittest.TestCase):

    def init_run(self):
        self.feed_log = ReorderBufferStub()
        self.decode = Decode(self.feed_log)

        self.reg_file = RegisterFile(10, gpr_prefix='x')
        self.memory = SparseMemory()
        write_program(self.memory, TEST_WORDS)
        self.fetch = Fetch(self.reg_file,
                           self.memory,
                           self.decode,
                           NeverTaken())

    def test_fetch_decode_integration(self):
        """Ensure different operate and trigger orders produce TEST_PROGRAM."""

        for run in range(2):
            self.init_run()

            for _ in range(15):
                if run == 0:
                    self.decode.operate()
                    self.fetch.operate()
                    self.decode.trigger()
                    self.fetch.trigger()
                else:
                    self.fetch.operate()
                    self.decode.operate()
                    self.fetch.trigger()
                    self.decode.trigger()

            self.assertTrue(instruction_list_equal(self.feed_log.log,
                                                   TEST_PROGRAM))
