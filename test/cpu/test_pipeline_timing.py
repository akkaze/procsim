import unittest

from rv_asm import assemble_source

from procsim.config import load_config
from procsim.core.end_of_program import EndOfProgram
from procsim.core.pipeline_timing import PipelineTiming
from procsim.isa.opcode import Opcode
from procsim.memory.sparse import SparseMemory
from procsim.program import ElfProgram
from procsim.soc import SoC

ADD_SOURCE = '\n'.join('addi a0, a0, 1' for _ in range(8)) + '\nebreak\n'

LOAD_SOURCE = '''
la t0, value
lw a0, 0(t0)
ebreak

.section .data
.align 2
value:
.word 7
'''


def run_program(config, source, limit=5000):
    assembled = assemble_source(source)
    memory = SparseMemory()
    memory.write(assembled.text_base,
                 int.from_bytes(assembled.text, 'little'),
                 len(assembled.text))
    if assembled.data:
        memory.write(assembled.data_base,
                     int.from_bytes(assembled.data, 'little'),
                     len(assembled.data))
    program = ElfProgram(
        memory, assembled.entry, 0x7ffffff0,
        [(assembled.text_base, assembled.text_base + len(assembled.text))])
    soc = SoC(program, config)
    cycles = 0
    try:
        while cycles < limit:
            try:
                soc.tick()
            except EndOfProgram:
                processor = soc.processor
                return (cycles + 1, processor.register_file['x10'],
                        processor.decode.latency, processor.timing)
            cycles += 1
        raise AssertionError('program did not halt within %d ticks' % limit)
    finally:
        soc.finalize()


class TestPipelineTiming(unittest.TestCase):

    def test_defaults_match_legacy_instruction_delays(self):
        timing = PipelineTiming.from_config(load_config(None))
        self.assertEqual(timing.pipeline_depth, 1)
        self.assertEqual(timing.stage_latency, 1)
        self.assertEqual(timing.pipeline_latency, 1)
        self.assertEqual(timing.instruction_delay(Opcode.ADD), 2)
        self.assertEqual(timing.instruction_delay(Opcode.BEQ), 2)
        self.assertEqual(timing.instruction_delay(Opcode.JALR), 1)
        self.assertEqual(timing.instruction_delay(Opcode.LW), 4)
        self.assertEqual(timing.instruction_delay(Opcode.FSW), 4)
        self.assertEqual(timing.instruction_delay(Opcode.VADD_VV), 3)
        self.assertEqual(timing.instruction_delay(Opcode.VLE32_V), 4)
        self.assertEqual(timing.instruction_delay(Opcode.FADD_S), 4)
        self.assertEqual(timing.instruction_delay(Opcode.FDIV_S), 10)
        self.assertEqual(timing.instruction_delay(Opcode.FSQRT_S), 14)

    def test_invalid_depths_are_rejected(self):
        base = dict(pipeline_depth=1, stage_latency=1,
                    alu_latency=2, branch_latency=2,
                    jump_latency=1, load_store_latency=4, vector_latency=3,
                    fp_latency=4, fp_div_latency=10, fp_sqrt_latency=14)
        for kwargs in ({'pipeline_depth': 0}, {'stage_latency': 0},
                       {'alu_latency': -1},
                       {'branch_latency': 1.5}, {'jump_latency': True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    PipelineTiming(**{**base, **kwargs})

    def test_config_defaults_match_code_defaults(self):
        values = load_config(None)['pipeline']
        timing = PipelineTiming.from_config(load_config(None))
        self.assertEqual(values['pipeline_depth'], timing.pipeline_depth)
        self.assertEqual(values['stage_latency'], timing.stage_latency)
        self.assertEqual(values['alu_latency'], timing.alu_latency)
        self.assertEqual(values['load_store_latency'],
                         timing.load_store_latency)
        self.assertEqual(values['fp_sqrt_latency'], timing.fp_sqrt_latency)


class TestConfiguredPipelineDepth(unittest.TestCase):

    def test_pipeline_depth_adds_latency(self):
        baseline_config = load_config(None)
        deep_config = load_config(None)
        deep_config['pipeline']['pipeline_depth'] = 6
        baseline, result, latency, _ = run_program(baseline_config, ADD_SOURCE)
        deep, deep_result, deep_latency, _ = run_program(deep_config,
                                                         ADD_SOURCE)
        self.assertEqual(latency, 1)
        self.assertEqual(deep_latency, 6)
        self.assertEqual(result, 8)
        self.assertEqual(deep_result, 8)
        self.assertGreater(deep, baseline)

    def test_stage_latency_multiplies_pipeline_latency(self):
        baseline_config = load_config(None)
        slow_config = load_config(None)
        slow_config['pipeline']['pipeline_depth'] = 2
        slow_config['pipeline']['stage_latency'] = 3
        baseline, result, _, _ = run_program(baseline_config, ADD_SOURCE)
        slow, slow_result, latency, timing = run_program(slow_config,
                                                         ADD_SOURCE)
        self.assertEqual(latency, 6)
        self.assertEqual(timing.pipeline_latency, 6)
        self.assertEqual(result, 8)
        self.assertEqual(slow_result, 8)
        self.assertGreater(slow, baseline)

    def test_alu_latency_adds_latency(self):
        baseline_config = load_config(None)
        slow_config = load_config(None)
        slow_config['pipeline']['alu_latency'] = 6
        baseline, result, _, _ = run_program(baseline_config, ADD_SOURCE)
        slow, slow_result, _, _ = run_program(slow_config, ADD_SOURCE)
        self.assertEqual(result, 8)
        self.assertEqual(slow_result, 8)
        self.assertGreater(slow, baseline)

    def test_load_store_latency_adds_latency(self):
        baseline_config = load_config(None)
        slow_config = load_config(None)
        slow_config['pipeline']['load_store_latency'] = 12
        baseline, result, _, _ = run_program(baseline_config, LOAD_SOURCE)
        slow, slow_result, _, _ = run_program(slow_config, LOAD_SOURCE)
        self.assertEqual(result, 7)
        self.assertEqual(slow_result, 7)
        self.assertGreater(slow, baseline)

    def test_processor_exposes_configured_timing(self):
        config = load_config(None)
        config['pipeline']['vector_latency'] = 5
        _, _, _, timing = run_program(config, 'addi a0, a0, 3\nebreak\n')
        self.assertEqual(timing.vector_latency, 5)
        self.assertEqual(timing.alu_latency, 2)


if __name__ == '__main__':
    unittest.main()
