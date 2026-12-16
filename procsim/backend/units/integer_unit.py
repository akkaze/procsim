from typing import Any

from procsim.backend.units.execution_unit import ExecutionUnit
from procsim.backend.instructions.scalar.integer_logical import IntegerLogical
from procsim.core.logging import get_logger

log = get_logger('integer_unit')


class _PipelineEntry:
    """One in-flight instruction and its remaining pipeline latency."""

    instruction: Any
    remaining: int

    def __init__(self, instruction, remaining) -> None:
        self.instruction = instruction
        self.remaining = remaining

    @property
    def stage(self) -> int:
        """1-based pipeline stage the instruction currently occupies.

        An instruction enters at stage 1 (``remaining == DELAY - 1``) and
        reaches the final stage ``DELAY`` when ``remaining`` hits 0.
        """
        return self.instruction.DELAY - self.remaining


class IntegerUnit(ExecutionUnit):
    """A pipelined integer ExecutionUnit for integer and logical ops.

    The unit accepts one new instruction per cycle and publishes its result
    ``DELAY`` cycles later, so it sustains one result per cycle instead of one
    result per ``DELAY`` cycles. Several instructions may be in flight at
    different pipeline stages at the same time.

    Args:
        broadcast_bus: BroadcastBus to publish Results to.
    """

    def __init__(self, broadcast_bus):
        super().__init__()
        self.broadcast_bus = broadcast_bus
        self.current = []
        self.future = []

    def feed(self, instruction):
        """Feed the IntegerUnit an Instruction to execute.

        Args:
            instruction: An IntegerLogical Instruction to execute.
        """
        assert not self.future, 'IntegerUnit fed twice in one cycle'
        entry = _PipelineEntry(instruction, max(0, instruction.DELAY - 1))
        self.future.append(entry)
        log.debug('integer_unit.feed',
                  tag=instruction.tag,
                  delay=instruction.DELAY,
                  stage=entry.stage)

    def full(self):
        """Return True if the unit already accepted an instruction this cycle."""
        return bool(self.future)

    def operate(self):
        """Publish Results of instructions that reached the last stage."""
        for entry in self.current:
            if entry.remaining == 0:
                result = entry.instruction.execute()
                log.debug('integer_unit.execute',
                          tag=result.tag,
                          value=result.value,
                          stage=entry.stage)
                self.broadcast_bus.publish(result)

    def trigger(self):
        """Advance every in-flight instruction by one pipeline stage."""
        advancing = []
        for entry in self.current:
            if entry.remaining > 0:
                entry.remaining -= 1
                advancing.append(entry)
        advancing.extend(self.future)
        self.current = advancing
        self.future = []

    def capability(self):
        return IntegerLogical

    def flush(self, tags=None):
        if tags is not None:
            discarded = set(tags)
            self.current = [entry for entry in self.current
                            if entry.instruction.tag not in discarded]
            self.future = [entry for entry in self.future
                           if entry.instruction.tag not in discarded]
            return
        self.current = []
        self.future = []
