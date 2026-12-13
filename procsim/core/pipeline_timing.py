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


class PipelineTiming:
    """Configurable stage depths for the in-order front end and execution.

    ``decode_depth`` is the number of decode pipeline stages: an instruction
    entering the decode stage is dispatched to the ROB ``decode_depth`` cycles
    later, while instructions in different stages progress simultaneously so
    the steady-state throughput is unchanged. The remaining values are
    execution latencies selected by opcode class.
    """

    def __init__(self, decode_depth, alu_latency, branch_latency,
                 jump_latency, load_store_latency, vector_latency,
                 fp_latency, fp_div_latency, fp_sqrt_latency):
        """All latency values are required; they must come from
        ``pipeline.yaml`` via :meth:`from_config`. There are no hard-coded
        fallbacks so the config file is the single source of truth.
        """
        self.decode_depth = self._depth('decode_depth', decode_depth)
        self.alu_latency = self._depth('alu_latency', alu_latency)
        self.branch_latency = self._depth('branch_latency', branch_latency)
        self.jump_latency = self._depth('jump_latency', jump_latency)
        self.load_store_latency = self._depth('load_store_latency',
                                             load_store_latency)
        self.vector_latency = self._depth('vector_latency', vector_latency)
        self.fp_latency = self._depth('fp_latency', fp_latency)
        self.fp_div_latency = self._depth('fp_div_latency', fp_div_latency)
        self.fp_sqrt_latency = self._depth('fp_sqrt_latency', fp_sqrt_latency)

    @staticmethod
    def _depth(name, value):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError('%s must be an integer >= 1' % name)
        return value

    @classmethod
    def from_config(cls, config):
        values = config.get('pipeline', {})
        required = ('decode_depth', 'alu_latency', 'branch_latency',
                    'jump_latency', 'load_store_latency', 'vector_latency',
                    'fp_latency', 'fp_div_latency', 'fp_sqrt_latency')
        missing = [k for k in required if k not in values]
        if missing:
            raise KeyError(
                'pipeline.yaml 缺少必需字段: %s' % ', '.join(missing))
        return cls(
            decode_depth=values['decode_depth'],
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
        if opcode in (LOADS | STORES | FP_LOADS | FP_STORES
                      | VECTOR_LOADS | VECTOR_STORES):
            return self.load_store_latency
        if opcode == Opcode.FSQRT_S:
            return self.fp_sqrt_latency
        if opcode == Opcode.FDIV_S:
            return self.fp_div_latency
        if opcode in FP_INSTRUCTIONS:
            return self.fp_latency
        if opcode in VECTOR_INSTRUCTIONS:
            return self.vector_latency
        if opcode in CONDITIONAL_BRANCHES:
            return self.branch_latency
        if opcode in JUMPS:
            return self.jump_latency
        return self.alu_latency

    def __repr__(self):
        return ('PipelineTiming(decode_depth=%d, alu_latency=%d, '
                'branch_latency=%d, jump_latency=%d, load_store_latency=%d, '
                'vector_latency=%d, fp_latency=%d, fp_div_latency=%d, '
                'fp_sqrt_latency=%d)'
                % (self.decode_depth, self.alu_latency, self.branch_latency,
                   self.jump_latency, self.load_store_latency,
                   self.vector_latency, self.fp_latency,
                   self.fp_div_latency, self.fp_sqrt_latency))
