"""Live multi-panel performance dashboard for the --plot option.

The dashboard only renders; all sampling happens in
``procsim.core.tracing.trace.PerformanceTracer``, which also writes the CSV trace.
"""

from procsim.core.tracing.bottleneck import REASONS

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
    histogram. Redrawing is throttled so the simulation is not slowed down
    by per-cycle rendering.

    Args:
        soc: SoC being simulated.
        tracer: PerformanceTracer supplying per-cycle rows.
        window: Number of recent cycles shown in the time-series panels.
        redraw_interval: Redraw every this many cycles.
        gif_path: If set, record frames and save an animated GIF here on close.
        interactive: If True, show a live window; if False, only record.
    """

    def __init__(self, soc, tracer, window=200, redraw_interval=25,
                 gif_path=None, interactive=True):
        import matplotlib.pyplot as plt

        self.soc = soc
        self.tracer = tracer
        self.plt = plt
        self.window = window
        self.redraw_interval = redraw_interval
        self.gif_path = gif_path
        self.interactive = interactive
        self._frames = []
        self._frame_every = 1
        self._redraw_count = 0
        self.max_frames = 100
        self.frame_duration_ms = 90
        processor = soc.processor
        self.rob = processor.reorder_buffer
        self.width = processor.superscalar_width

        if interactive:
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
        """Redraw when due; sampling is done by the tracer each cycle."""
        if self.soc.clock.n_ticks % self.redraw_interval == 0:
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
        xs, ys = [], []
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
        rows = self.tracer.rows[-self.window:]
        if not rows:
            return
        cycles = [row[0] for row in rows]
        committed = [row[1] for row in rows]
        fetched = [row[2] for row in rows]
        occupancy = [row[3] for row in rows]
        correct = [row[4] for row in rows]
        incorrect = [row[5] for row in rows]
        l1i_acc = [row[6] for row in rows]
        l1i_hit = [row[7] for row in rows]
        l1d_acc = [row[8] for row in rows]
        l1d_hit = [row[9] for row in rows]
        kernel = max(1, self.window // 20)

        xs, ys = self._smooth(committed, kernel)
        self.line_ipc.set_data([cycles[i] for i in xs], ys)
        ticks = max(1, self.soc.clock.n_ticks)
        self.line_avg.set_data([cycles[0], cycles[-1]],
                               [self.rob.n_committed / ticks] * 2)

        xs, ys = self._smooth(fetched, kernel)
        self.line_fetch.set_data([cycles[i] for i in xs], ys)

        self.line_occ.set_data(cycles, occupancy)

        xs, ys = self._ratio_series(correct,
                                    [c + i for c, i in zip(correct, incorrect)],
                                    kernel)
        self.line_bpa.set_data([cycles[i] for i in xs], ys)

        xs, ys = self._ratio_series(l1i_hit, l1i_acc, kernel)
        self.line_l1i.set_data([cycles[i] for i in xs], ys)
        xs, ys = self._ratio_series(l1d_hit, l1d_acc, kernel)
        self.line_l1d.set_data([cycles[i] for i in xs], ys)

        for ax in (self.line_ipc.axes, self.line_fetch.axes,
                   self.line_occ.axes, self.line_bpa.axes,
                   self.line_l1i.axes):
            ax.set_xlim(cycles[0], max(cycles[0] + 1, cycles[-1]))

        self._redraw_bottlenecks()
        self.fig.tight_layout()
        self.fig.canvas.draw_idle()
        if self.gif_path:
            self._redraw_count += 1
            if self._redraw_count % self._frame_every == 0:
                self._capture_frame()
        if self.interactive:
            self.plt.pause(0.001)

    def _capture_frame(self):
        """Grab the current canvas as a downscaled RGB frame for the GIF."""
        import numpy as np
        from PIL import Image

        self.fig.canvas.draw()
        buf = np.asarray(self.fig.canvas.buffer_rgba())
        frame = Image.fromarray(buf).convert('RGB')
        frame.thumbnail((900, 450))
        self._frames.append(frame)
        if len(self._frames) > self.max_frames:
            # Keep the animation bounded by halving the capture rate.
            self._frames = self._frames[::2]
            self._frame_every *= 2

    def _save_gif(self):
        if not self._frames:
            return
        self._frames[0].save(self.gif_path, save_all=True,
                             append_images=self._frames[1:],
                             duration=self.frame_duration_ms, loop=0)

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
        """Save the GIF if requested and keep the final frame on screen."""
        self._redraw()
        if self.gif_path:
            self._save_gif()
        if self.interactive:
            self.plt.ioff()
            self.plt.show()
