from copy import copy
from typing import Any

from procsim.backend.result import Result
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage

log = get_logger('reservation_station')

class ReservationStation(PipelineStage):
    """A ReservationStation that buffers Instructions until all of their
    execution requirements are met.

    Args:
        capacity: Size of the buffer.  (Max Instructions that can be contained
            within the ReservationStation at any one time.)
    """

    CAPACITY: int
    width: int
    execution_units: Any
    current_buffer: list[Any]
    future_buffer: list[Any]
    _caps_cache: dict[type, tuple[Any, ...]]

    def __init__(self, capacity: int = 32, width: int = 4) -> None:
        super().__init__()
        self.execution_units = {}
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        self.CAPACITY = capacity
        self.width = width
        self.current_buffer = []
        self.future_buffer = []
        self._caps_cache = {}

    def feed(self, instruction: Any) -> None:
        """Insert an Instruction into the ReservationStation.

        Args:
            instruction: Instruction to insert.
        """
        assert len(self.future_buffer) < self.CAPACITY,\
            'ReservationStation fed when full'
        self.future_buffer.append(instruction)
        log.debug('reservation_station.feed',
                  tag=instruction.tag,
                  buffered=len(self.future_buffer))

    def full(self) -> bool:
        """Return True if the ReservationStation is full.

        Returns:
            True if the ReservationStation is unable to be fed more
            Instructions.
        """
        return len(self.future_buffer) == self.CAPACITY

    def operate(self) -> None:
        """Issue fed Instructions to capable and non-full ExecutionUnits.

        Raises:
            AssertionError if no ExecutionUnits exist that are capable of
            executing the Instruction.
        """
        n_dispatch = 0

        for i, instruction in enumerate(self.current_buffer):
            if n_dispatch == self.width:
                break
            if not instruction.can_dispatch():
                continue
            # Resolve the capable classes once per concrete instruction type.
            # ``type(...).__mro__`` is used instead of isinstance because mypyc
            # corrupts ABCMeta's subclass caches for compiled classes after
            # some simulation runs, making isinstance unreliable here.
            cls = type(instruction)
            caps = self._caps_cache.get(cls)
            if caps is None:
                caps = tuple(cap for cap in cls.__mro__
                             if cap in self.execution_units)
                self._caps_cache[cls] = caps
            assert caps, 'Instruction %r has no ExecutionUnit' % instruction
            for cap in caps:
                unit = None
                for candidate in self.execution_units[cap]:
                    if not candidate.full():
                        unit = candidate
                        break
                if unit is not None:
                    unit.feed(instruction)
                    del self.future_buffer[i - n_dispatch]
                    n_dispatch += 1
                    log.debug('reservation_station.dispatch',
                              tag=instruction.tag,
                              unit=type(unit).__name__,
                              unit_id=id(unit),
                              buffered=len(self.future_buffer))
                    break

    def trigger(self) -> None:
        """Free up buffer space by removing the issued Instructions."""
        self.current_buffer = self.future_buffer
        self.future_buffer = copy(self.current_buffer)

    def register(self, execution_unit: Any) -> None:
        """Enable the ReservationStation to issue Instructions to the unit.

        Args:
            execution_unit: ExecutionUnit to register with the
                ReservationStation.
        """
        self.execution_units.setdefault(execution_unit.capability(),
                                        set()).add(execution_unit)
        self._caps_cache.clear()

    def receive(self, result: Result) -> None:
        log.debug('reservation_station.receive',
                  tag=result.tag,
                  value=result.value,
                  waiting=len(self.future_buffer))
        for instruction in self.future_buffer:
            instruction.receive(result)

    def flush(self, tags: Any = None) -> None:  # type: ignore[override]
        """Flush all entries, or only instructions selected for replay."""
        log.debug('reservation_station.flush',
                  buffered=len(self.future_buffer),
                  replay=tags is not None)
        if tags is None:
            self.current_buffer = []
            self.future_buffer = []
        else:
            discarded = set(tags)
            self.current_buffer = [ins for ins in self.current_buffer
                                   if ins.tag not in discarded]
            self.future_buffer = [ins for ins in self.future_buffer
                                  if ins.tag not in discarded]
        for units in self.execution_units.values():
            for unit in units:
                if tags is None:
                    unit.flush()
                else:
                    unit.flush(tags)
