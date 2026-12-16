from procsim.isa.opcode import (
    CONDITIONAL_BRANCHES,
    FP_INSTRUCTIONS,
    FP_LOADS,
    FP_STORES,
    JUMPS,
    LOADS,
    STORES,
    VECTOR_INSTRUCTIONS,
    VECTOR_LOADS,
    VECTOR_STORES,
    Opcode,
)

# Latency class of every opcode, resolved once at import time. Instructions
# look their latency up by ``Opcode.value`` so the hot path hashes an int
# instead of the Enum.
_DELAY_ALU = 0
_DELAY_LOAD_STORE = 1
_DELAY_FP_SQRT = 2
_DELAY_FP_DIV = 3
_DELAY_FP = 4
_DELAY_VECTOR = 5
_DELAY_BRANCH = 6
_DELAY_JUMP = 7


def _delay_class(opcode):
    if opcode in (LOADS | STORES | FP_LOADS | FP_STORES
                  | VECTOR_LOADS | VECTOR_STORES):
        return _DELAY_LOAD_STORE
    if opcode == Opcode.FSQRT_S:
        return _DELAY_FP_SQRT
    if opcode == Opcode.FDIV_S:
        return _DELAY_FP_DIV
    if opcode in FP_INSTRUCTIONS:
        return _DELAY_FP
    if opcode in VECTOR_INSTRUCTIONS:
        return _DELAY_VECTOR
    if opcode in CONDITIONAL_BRANCHES:
        return _DELAY_BRANCH
    if opcode in JUMPS:
        return _DELAY_JUMP
    return _DELAY_ALU


_DELAY_CLASS = {opcode.value: _delay_class(opcode) for opcode in Opcode}


class PipelineTiming:
    """Configurable pipeline depth and stage latencies.

    ``pipeline_depth`` is the number of front-end pipeline stages, including
    the decode stage. The processor inserts ``pipeline_depth - 1`` pipeline
    registers between Fetch and Decode and keeps Decode at a single stage.
    ``stage_latency`` is the number of cycles every stage takes, so an
    instruction spends ``pipeline_depth * stage_latency`` cycles in the front
    end and a new instruction group leaves it once every ``stage_latency``
    cycles. The remaining values are execution latencies selected by opcode
    class.
    """

    def __init__(self, pipeline_depth, stage_latency, alu_latency,
                 branch_latency, jump_latency, load_store_latency,
                 vector_latency, fp_latency, fp_div_latency, fp_sqrt_latency):
        """All latency values are required; they must come from
        ``pipeline.yaml`` via :meth:`from_config`. There are no hard-coded
        fallbacks so the config file is the single source of truth.
        """
        self.pipeline_depth = self._depth('pipeline_depth', pipeline_depth)
        self.stage_latency = self._depth('stage_latency', stage_latency)
        self.alu_latency = self._depth('alu_latency', alu_latency)
        self.branch_latency = self._depth('branch_latency', branch_latency)
        self.jump_latency = self._depth('jump_latency', jump_latency)
        self.load_store_latency = self._depth('load_store_latency',
                                             load_store_latency)
        self.vector_latency = self._depth('vector_latency', vector_latency)
        self.fp_latency = self._depth('fp_latency', fp_latency)
        self.fp_div_latency = self._depth('fp_div_latency', fp_div_latency)
        self.fp_sqrt_latency = self._depth('fp_sqrt_latency', fp_sqrt_latency)
        latencies = (self.alu_latency, self.load_store_latency,
                     self.fp_sqrt_latency, self.fp_div_latency,
                     self.fp_latency, self.vector_latency,
                     self.branch_latency, self.jump_latency)
        self._delay_by_opcode = {value: latencies[delay_class]
                                 for value, delay_class in _DELAY_CLASS.items()}

    @property
    def pipeline_latency(self) -> int:
        """Cycles an instruction spends in the front-end pipeline."""
        return self.pipeline_depth * self.stage_latency

    @staticmethod
    def _depth(name, value):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError('%s must be an integer >= 1' % name)
        return value

    @classmethod
    def from_config(cls, config):
        values = config.get('pipeline', {})
        required = ('pipeline_depth', 'stage_latency', 'alu_latency',
                    'branch_latency', 'jump_latency', 'load_store_latency',
                    'vector_latency', 'fp_latency', 'fp_div_latency',
                    'fp_sqrt_latency')
        missing = [k for k in required if k not in values]
        if missing:
            raise KeyError(
                'pipeline.yaml 缺少必需字段: %s' % ', '.join(missing))
        return cls(
            pipeline_depth=values['pipeline_depth'],
            stage_latency=values['stage_latency'],
            alu_latency=values['alu_latency'],
            branch_latency=values['branch_latency'],
            jump_latency=values['jump_latency'],
            load_store_latency=values['load_store_latency'],
            vector_latency=values['vector_latency'],
            fp_latency=values['fp_latency'],
            fp_div_latency=values['fp_div_latency'],
            fp_sqrt_latency=values['fp_sqrt_latency'],
        )

    def instruction_delay(self, opcode):
        try:
            return self._delay_by_opcode[opcode.value]
        except (AttributeError, KeyError):
            return self.alu_latency

    def __repr__(self):
        return ('PipelineTiming(pipeline_depth=%d, stage_latency=%d, '
                'alu_latency=%d, branch_latency=%d, jump_latency=%d, '
                'load_store_latency=%d, vector_latency=%d, fp_latency=%d, '
                'fp_div_latency=%d, fp_sqrt_latency=%d)'
                % (self.pipeline_depth, self.stage_latency,
                   self.alu_latency, self.branch_latency, self.jump_latency,
                   self.load_store_latency, self.vector_latency,
                   self.fp_latency, self.fp_div_latency,
                   self.fp_sqrt_latency))
