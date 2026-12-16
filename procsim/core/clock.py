import structlog

from procsim.core.clocked import Clocked
from procsim.core.logging import debug_enabled


class ClockEntry:
    """A registered component and the next time its clock edge fires."""

    component: Clocked
    period_fs: int
    next_fs: int

    def __init__(self, component: Clocked, period_fs: int,
                 next_fs: int) -> None:
        self.component = component
        self.period_fs = period_fs
        self.next_fs = next_fs


class Clock:
    """Coordinate components with independent frequencies in CPU-cycle time.

    ``n_ticks`` always counts CPU cycles. Components registered at other
    frequencies operate only on their own clock edges.
    """

    components: list[Clocked]
    n_ticks: int
    frequency_mhz: float
    cpu_period_fs: int
    time_fs: int
    _schedule: list[ClockEntry]
    _uniform: bool

    def __init__(self, frequency_mhz: float = 1000.0) -> None:
        if frequency_mhz <= 0:
            raise ValueError('CPU frequency must be > 0')
        self.components = []
        self.n_ticks = 0
        self.frequency_mhz = frequency_mhz
        self.cpu_period_fs = round(1_000_000_000 / frequency_mhz)
        self.time_fs = 0
        self._schedule = []
        self._uniform = True

    def register(self, component: Clocked,
                 frequency_mhz: float | None = None) -> None:
        """Register a Clocked component with an optional independent frequency."""
        frequency_mhz = (self.frequency_mhz
                         if frequency_mhz is None else frequency_mhz)
        if frequency_mhz <= 0:
            raise ValueError('component frequency must be > 0')
        self.components.append(component)
        self._schedule.append(
            ClockEntry(component, round(1_000_000_000 / frequency_mhz), 0))
        self._uniform = all(entry.period_fs == self.cpu_period_fs
                            for entry in self._schedule)

    def operate(self) -> None:
        """Call operate on every registered component."""
        for comp in self.components:
            comp.operate()

    def trigger(self) -> None:
        """Call trigger on every registered component."""
        for comp in self.components:
            comp.trigger()

    def tick(self) -> None:
        """Advance one CPU cycle and run every component edge before its end."""
        target_fs = self.time_fs + self.cpu_period_fs
        if self._uniform:
            # Fast path: every component runs at the CPU frequency, so every
            # edge fires on this cycle. The observable order matches the
            # general path below: all operate, then all trigger. The edge time
            # is the start of the cycle, like ``event_fs`` there.
            if debug_enabled():
                structlog.contextvars.bind_contextvars(cpu_cycle=self.n_ticks,
                                                       time_fs=self.time_fs)
            self.time_fs = target_fs
            for entry in self._schedule:
                entry.component.operate()
            for entry in self._schedule:
                entry.component.trigger()
            for entry in self._schedule:
                entry.next_fs += entry.period_fs
            self.n_ticks += 1
            return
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
