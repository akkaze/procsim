import structlog

from dataclasses import dataclass

from procsim.core.clocked import Clocked
from procsim.core.logging import debug_enabled


@dataclass
class ClockEntry:
    """A registered component and the next time its clock edge fires."""

    component: Clocked
    period_fs: int
    next_fs: int


class Clock:
    """Coordinate components with independent frequencies in CPU-cycle time.

    ``n_ticks`` always counts CPU cycles. Components registered at other
    frequencies operate only on their own clock edges.
    """

    def __init__(self, frequency_mhz=1000.0):
        if frequency_mhz <= 0:
            raise ValueError('CPU frequency must be > 0')
        self.components = []
        self.n_ticks = 0
        self.frequency_mhz = frequency_mhz
        self.cpu_period_fs = round(1_000_000_000 / frequency_mhz)
        self.time_fs = 0
        self._schedule = []

    def register(self, component, frequency_mhz=None):
        """Register a Clocked component with an optional independent frequency."""
        frequency_mhz = self.frequency_mhz if frequency_mhz is None else frequency_mhz
        if frequency_mhz <= 0:
            raise ValueError('component frequency must be > 0')
        self.components.append(component)
        self._schedule.append(
            ClockEntry(component, round(1_000_000_000 / frequency_mhz), 0))

    def operate(self):
        """Call operate on every registered component."""
        for comp in self.components:
            comp.operate()

    def trigger(self):
        """Call trigger on every registered component."""
        for comp in self.components:
            comp.trigger()

    def tick(self):
        """Advance one CPU cycle and run every component edge before its end."""
        target_fs = self.time_fs + self.cpu_period_fs
        while True:
            pending = [entry for entry in self._schedule
                       if entry.next_fs < target_fs]
            if not pending:
                break
            event_fs = min(entry.next_fs for entry in pending)
            due = [entry for entry in pending if entry.next_fs == event_fs]
            self.time_fs = event_fs
            if debug_enabled():
                structlog.contextvars.bind_contextvars(cpu_cycle=self.n_ticks,
                                                       time_fs=event_fs)

            # Preserve two-phase updates between all components on this edge.
            for entry in due:
                entry.component.operate()
            for entry in due:
                entry.component.trigger()
            for entry in due:
                entry.next_fs += entry.period_fs

        self.time_fs = target_fs
        self.n_ticks += 1
