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

    def __init__(self, soc):
        super().__init__()
        self.soc = soc
        processor = soc.processor
        self.rob = processor.reorder_buffer
        self.fetch = processor.fetch
        self.l1i = processor.l1i
        self.l1d = processor.l1d
        self.rows = []
        self._last = dict(committed=0, fetched=0, correct=0, incorrect=0,
                          l1i_acc=0, l1i_hit=0, l1d_acc=0, l1d_hit=0)

    def operate(self):
        """Append one row of per-cycle deltas for the current cycle."""
        rob = self.rob
        now = dict(committed=rob.n_committed,
                   fetched=self.fetch.n_instructions_fetched,
                   correct=rob.n_branch_correct,
                   incorrect=rob.n_branch_incorrect,
                   l1i_acc=self.l1i.n_accesses,
                   l1i_hit=self.l1i.n_hits,
                   l1d_acc=self.l1d.n_accesses,
                   l1d_hit=self.l1d.n_hits)
        last = self._last
        self.rows.append((
            self.soc.clock.n_ticks,
            now['committed'] - last['committed'],
            now['fetched'] - last['fetched'],
            len(rob.current_queue),
            now['correct'] - last['correct'],
            now['incorrect'] - last['incorrect'],
            now['l1i_acc'] - last['l1i_acc'],
            now['l1i_hit'] - last['l1i_hit'],
            now['l1d_acc'] - last['l1d_acc'],
            now['l1d_hit'] - last['l1d_hit'],
            self.soc.bottleneck.current_reason or '',
        ))
        self._last = now

    def trigger(self):
        pass

    def write_csv(self, path):
        """Write the collected trace to ``path`` as CSV."""
        import csv
        with open(path, 'w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(self.FIELDS)
            writer.writerows(self.rows)
