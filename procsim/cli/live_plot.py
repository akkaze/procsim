"""Live multi-panel performance dashboard for the --plot option."""

from collections import deque

from procsim.core.bottleneck import REASONS

SHORT_LABELS = {
    'branch_mispredict': 'branch mispredict',
    'instruction_fetch': 'fetch / L1I',
    'front_end_full': 'front-end full',
    'execution_latency': 'backend latency',
    'in_order_commit': 'in-order commit',
    'memory_order_replay': 'memory replay',
    'pipeline_drain': 'fill / drain',
    'throughput': 'at capacity',
}


class LivePlot:
    """Real-time pipeline performance plots over a sliding window.

    Six panels track throughput, front-end supply, in-flight occupancy,
    branch prediction, cache hit rates, and the cumulative bottleneck
    histogram. Counters are sampled every cycle but redrawing is throttled,
    so the simulation is not slowed down by per-cycle rendering.

    Args:
        soc: SoC whose processor and bottleneck profiler are sampled.
        window: Number of recent cycles shown in the time-series panels.
        redraw_interval: Redraw every this many cycles.
    """

    def __init__(self, soc, window=200, redraw_interval=25):
        import matplotlib.pyplot as plt

        self.soc = soc
        self.plt = plt
        self.window = window
        self.redraw_interval = redraw_interval
        processor = soc.processor
        self.rob = processor.reorder_buffer
        self.fetch = processor.fetch
        self.l1i = processor.l1i
        self.l1d = processor.l1d
        self.width = processor.superscalar_width

        self.cycles = deque(maxlen=window)
        self.committed = deque(maxlen=window)
        self.fetched = deque(maxlen=window)
        self.occupancy = deque(maxlen=window)
        self.branch_correct = deque(maxlen=window)
        self.branch_incorrect = deque(maxlen=window)
        self.l1i_acc = deque(maxlen=window)
        self.l1i_hit = deque(maxlen=window)
        self.l1d_acc = deque(maxlen=window)
        self.l1d_hit = deque(maxlen=window)
        self._last = dict(committed=0, fetched=0, correct=0, incorrect=0,
                          l1i_acc=0, l1i_hit=0, l1d_acc=0, l1d_hit=0)

        plt.ion()
        self.fig, axes = plt.subplots(2, 3, figsize=(16, 8))
        self.fig.canvas.manager.set_window_title('procsim live performance')

        ax = axes[0][0]
        ax.set_title('Instruction throughput')
        ax.set_ylim(0, self.width)
        ax.set_ylabel('IPC')
        ax.set_xlabel('CPU cycle')
        self.line_ipc, = ax.plot([], [], color='C0', label='window')
        self.line_avg, = ax.plot([], [], color='C0', linestyle='--',
                                 label='average')
        ax.legend(loc='upper right', fontsize=8)

        ax = axes[0][1]
        ax.set_title('Front-end supply')
        ax.set_ylim(0, self.width)
        ax.set_ylabel('fetched/cycle')
        ax.set_xlabel('CPU cycle')
        self.line_fetch, = ax.plot([], [], color='C1')

        ax = axes[0][2]
        ax.set_title('ROB in-flight occupancy')
        ax.set_ylim(0, self.rob.CAPACITY)
        ax.set_ylabel('instructions')
        ax.set_xlabel('CPU cycle')
        self.line_occ, = ax.plot([], [], color='C2')

        ax = axes[1][0]
        ax.set_title('Branch prediction accuracy')
        ax.set_ylim(0, 1.05)
        ax.set_xlabel('CPU cycle')
        self.line_bpa, = ax.plot([], [], color='C3')

        ax = axes[1][1]
        ax.set_title('Cache hit rate')
        ax.set_ylim(0, 1.05)
        ax.set_xlabel('CPU cycle')
        self.line_l1i, = ax.plot([], [], color='C4', label='L1I')
        self.line_l1d, = ax.plot([], [], color='C5', label='L1D')
        ax.legend(loc='lower right', fontsize=8)

        self.ax_bn = axes[1][2]
        self.ax_bn.set_title('Bottleneck distribution (cumulative)')
        self.ax_bn.set_xlabel('share of cycles')

        self.fig.tight_layout()

    def update(self):
        """Sample counters for this cycle and redraw when due."""
        tick = self.soc.clock.n_ticks
        now = dict(committed=self.rob.n_committed,
                   fetched=self.fetch.n_instructions_fetched,
                   correct=self.rob.n_branch_correct,
                   incorrect=self.rob.n_branch_incorrect,
                   l1i_acc=self.l1i.n_accesses,
                   l1i_hit=self.l1i.n_hits,
                   l1d_acc=self.l1d.n_accesses,
                   l1d_hit=self.l1d.n_hits)
        last = self._last
        self.cycles.append(tick)
        self.committed.append(now['committed'] - last['committed'])
        self.fetched.append(now['fetched'] - last['fetched'])
        self.occupancy.append(len(self.rob.current_queue))
        self.branch_correct.append(now['correct'] - last['correct'])
        self.branch_incorrect.append(now['incorrect'] - last['incorrect'])
        self.l1i_acc.append(now['l1i_acc'] - last['l1i_acc'])
        self.l1i_hit.append(now['l1i_hit'] - last['l1i_hit'])
        self.l1d_acc.append(now['l1d_acc'] - last['l1d_acc'])
        self.l1d_hit.append(now['l1d_hit'] - last['l1d_hit'])
        self._last = now
        if tick % self.redraw_interval == 0:
            self._redraw()

    @staticmethod
    def _smooth(values, kernel):
        """Centred moving average used to keep per-cycle series readable."""
        if kernel <= 1 or len(values) < kernel:
            return list(range(len(values))), list(values)
        sums = [0]
        for value in values:
            sums.append(sums[-1] + value)
        xs, ys = [], []
        for end in range(kernel, len(values) + 1):
            xs.append(end - 1)
            ys.append((sums[end] - sums[end - kernel]) / kernel)
        return xs, ys

    @staticmethod
    def _ratio_series(numerator, denominator, kernel):
        """Moving-average ratio of two per-cycle delta series."""
        xs = []
        ys = []
        if len(numerator) < kernel or kernel <= 1:
            return xs, ys
        num_sums = [0]
        den_sums = [0]
        for num, den in zip(numerator, denominator):
            num_sums.append(num_sums[-1] + num)
            den_sums.append(den_sums[-1] + den)
        for end in range(kernel, len(numerator) + 1):
            den = den_sums[end] - den_sums[end - kernel]
            if den:
                xs.append(end - 1)
                ys.append((num_sums[end] - num_sums[end - kernel]) / den)
        return xs, ys

    def _redraw(self):
        x0 = self.cycles[0]
        kernel = max(1, self.window // 20)

        xs, ys = self._smooth(self.committed, kernel)
        self.line_ipc.set_data([x0 + i for i in xs], ys)
        ticks = max(1, self.soc.clock.n_ticks)
        self.line_avg.set_data([x0, self.cycles[-1]],
                               [self.rob.n_committed / ticks] * 2)

        xs, ys = self._smooth(self.fetched, kernel)
        self.line_fetch.set_data([x0 + i for i in xs], ys)

        self.line_occ.set_data(list(self.cycles), list(self.occupancy))

        xs, ys = self._ratio_series(self.branch_correct,
                                    [c + i for c, i in
                                     zip(self.branch_correct,
                                         self.branch_incorrect)], kernel)
        self.line_bpa.set_data([x0 + i for i in xs], ys)

        xs, ys = self._ratio_series(self.l1i_hit, self.l1i_acc, kernel)
        self.line_l1i.set_data([x0 + i for i in xs], ys)
        xs, ys = self._ratio_series(self.l1d_hit, self.l1d_acc, kernel)
        self.line_l1d.set_data([x0 + i for i in xs], ys)

        for ax in (self.line_ipc.axes, self.line_fetch.axes,
                   self.line_occ.axes, self.line_bpa.axes,
                   self.line_l1i.axes):
            ax.set_xlim(x0, max(x0 + 1, self.cycles[-1]))

        self._redraw_bottlenecks()
        self.fig.tight_layout()
        self.fig.canvas.draw_idle()
        self.plt.pause(0.001)

    def _redraw_bottlenecks(self):
        counts = self.soc.bottleneck.counts
        total = max(1, sum(counts.values()))
        rows = [(reason, counts[reason] / total)
                for reason in REASONS if counts[reason]]
        rows.sort(key=lambda row: row[1], reverse=True)
        ax = self.ax_bn
        ax.clear()
        ax.set_title('Bottleneck distribution (cumulative)')
        ax.set_xlabel('share of cycles')
        if not rows:
            return
        labels = [SHORT_LABELS[reason] for reason, _ in rows]
        shares = [share for _, share in rows]
        colors = ['#9e9e9e' if reason == 'throughput' else 'C0'
                  for reason, _ in rows]
        ax.barh(range(len(rows)), shares, color=colors)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels(labels, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlim(0, 1)

    def close(self):
        """Keep the final frame on screen after the program ends."""
        self._redraw()
        self.plt.ioff()
        self.plt.show()
