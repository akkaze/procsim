from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage

log = get_logger('stage_queue')


class StageQueue(PipelineStage):
    """Pipeline registers inserted between the Fetch and Decode stages.

    ``stages`` registers sit in front of the single Decode stage, so together
    they form ``stages + 1`` front-end pipeline stages. Every
    ``stage_latency`` cycles all registers advance together: an instruction
    therefore takes ``(stages + 1) * stage_latency`` cycles to reach the
    reorder buffer while the steady-state throughput stays at up to ``width``
    instructions per advance.

    The unit exposes the same ``feed``/``full``/``flush``/``replay`` interface
    as Decode so Fetch can drive either one without knowing which is attached.
    """

    def __init__(self, decode, stages, width=4, stage_latency=1):
        super().__init__()
        if stages < 1:
            raise ValueError('stages must be >= 1')
        if width < 1:
            raise ValueError('width must be >= 1')
        if stage_latency < 1:
            raise ValueError('stage_latency must be >= 1')
        self.decode = decode
        self.width = width
        self.stage_latency = stage_latency
        self.cycles = 0
        self.fed = []
        self.registers = [[] for _ in range(stages)]

    @property
    def depth(self) -> int:
        """Number of pipeline registers this queue contributes."""
        return len(self.registers)

    def feed(self, instruction):
        assert len(self.fed) < self.width, 'StageQueue fed when full'
        self.fed.append(instruction)
        log.debug('stage_queue.feed', queued=len(self.fed))

    def full(self):
        return len(self.fed) >= self.width

    def operate(self):
        """Move the oldest register towards the Decode stage."""
        if not self.registers:
            return
        oldest = self.registers[-1]
        moved = 0
        while oldest and moved < self.width and not self.decode.full():
            self.decode.feed(oldest[0])
            del oldest[0]
            moved += 1
        if moved:
            log.debug('stage_queue.advance', moved=moved)

    def trigger(self):
        self.cycles += 1
        if self.cycles % self.stage_latency != 0:
            return
        # Shift every register at once; a register only moves when the one
        # after it is empty, which models back-pressure through the pipeline.
        for index in range(len(self.registers) - 1, 0, -1):
            if not self.registers[index]:
                self.registers[index] = self.registers[index - 1]
                self.registers[index - 1] = []
        if not self.registers[0]:
            self.registers[0] = self.fed
            self.fed = []
        log.debug('stage_queue.tick', cycles=self.cycles)

    def flush(self):
        self._clear()
        self.decode.flush()

    def replay(self):
        self._clear()
        self.decode.replay()

    def _clear(self):
        self.cycles = 0
        self.fed = []
        self.registers = [[] for _ in self.registers]
