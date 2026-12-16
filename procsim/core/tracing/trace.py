from procsim.core.clocked import Clocked


class PerformanceTracer(Clocked):
    """Record per-cycle performance counters and dump them to a CSV file.

    The tracer is registered on the clock after the bottleneck profiler, so
    every row captures the state produced that cycle. It runs whether or not
    --plot is enabled, giving a performance trace file on headless runs too;
    the live dashboard reads its rows for rendering.

    Args:
        soc: SoC whose processor and bottleneck profiler are sampled.
    """

    FIELDS = ('cycle', 'committed', 'fetched', 'rob_occupancy',
              'branch_correct', 'branch_incorrect',
              'l1i_accesses', 'l1i_hits', 'l1d_accesses', 'l1d_hits',
              'bottleneck')

    soc: object
    rob: object
    fetch: object
    l1i: object
    l1d: object
    clock: object
    bottleneck: object
    rows: list
    _last: tuple

    def __init__(self, soc):
        super().__init__()
        self.soc = soc
        processor = soc.processor
        self.rob = processor.reorder_buffer
        self.fetch = processor.fetch
        self.l1i = processor.l1i
        self.l1d = processor.l1d
        self.clock = soc.clock
        self.bottleneck = soc.bottleneck
        self.rows = []
        # Deltas are kept in a tuple rather than a dict: this runs every cycle.
        self._last = (0, 0, 0, 0, 0, 0, 0, 0)

    def operate(self):
        """Append one row of per-cycle deltas for the current cycle."""
        rob = self.rob
        clock_ticks = self.clock.n_ticks
        committed = rob.n_committed
        fetched = self.fetch.n_instructions_fetched
        correct = rob.n_branch_correct
        incorrect = rob.n_branch_incorrect
        l1i_acc = self.l1i.n_accesses
        l1i_hit = self.l1i.n_hits
        l1d_acc = self.l1d.n_accesses
        l1d_hit = self.l1d.n_hits
        last = self._last
        self.rows.append((
            clock_ticks,
            committed - last[0],
            fetched - last[1],
            len(rob.current_queue),
            correct - last[2],
            incorrect - last[3],
            l1i_acc - last[4],
            l1i_hit - last[5],
            l1d_acc - last[6],
            l1d_hit - last[7],
            self.bottleneck.current_reason or '',
        ))
        self._last = (committed, fetched, correct, incorrect,
                      l1i_acc, l1i_hit, l1d_acc, l1d_hit)

    def trigger(self):
        pass

    def write_csv(self, path):
        """Write the collected trace to ``path`` as CSV."""
        import csv
        with open(path, 'w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(self.FIELDS)
            writer.writerows(self.rows)
