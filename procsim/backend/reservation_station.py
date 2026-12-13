from collections import defaultdict
from copy import copy
from itertools import filterfalse
import inspect

from procsim.backend.subscriber import Subscriber
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage

log = get_logger('reservation_station')

class ReservationStation(PipelineStage, Subscriber):
    """A ReservationStation that buffers Instructions until all of their
    execution requirements are met.

    Args:
        capacity: Size of the buffer.  (Max Instructions that can be contained
            within the ReservationStation at any one time.)
    """

    def __init__(self, capacity=32, width=4):
        super().__init__()
        self.execution_units = defaultdict(set)
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        self.CAPACITY = capacity
        self.width = width
        self.current_buffer = []
        self.future_buffer = []

    def feed(self, instruction):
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

    def full(self):
        """Return True if the ReservationStation is full.

        Returns:
            True if the ReservationStation is unable to be fed more
            Instructions.
        """
        return len(self.future_buffer) == self.CAPACITY

    def operate(self):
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
            exist = False
            for cap in inspect.getmro(type(instruction)):
                units = self.execution_units[cap]
                exist = exist or units

                idle = {u for u in units if not u.full()}
                if idle:
                    unit = next(iter(idle))
                    unit.feed(instruction)
                    del self.future_buffer[i - n_dispatch]
                    n_dispatch += 1
                    log.debug('reservation_station.dispatch',
                              tag=instruction.tag,
                              unit=type(unit).__name__,
                              unit_id=id(unit),
                              buffered=len(self.future_buffer))
                    break
            assert exist, 'Instruction %r has no ExecutionUnit' % instruction

    def trigger(self):
        """Free up buffer space by removing the issued Instructions."""
        self.current_buffer = self.future_buffer
        self.future_buffer = copy(self.current_buffer)

    def register(self, execution_unit):
        """Enable the ReservationStation to issue Instructions to the unit.

        Args:
            execution_unit: ExecutionUnit to register with the
                ReservationStation.
        """
        self.execution_units[execution_unit.capability()].add(execution_unit)

    def receive(self, result):
        log.debug('reservation_station.receive',
                  tag=result.tag,
                  value=result.value,
                  waiting=len(self.future_buffer))
        for instruction in self.future_buffer:
            instruction.receive(result)

    def flush(self, tags=None):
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
