import unittest
from collections import OrderedDict

from procsim.cli.live_plot import LivePlot
from procsim.core.tracing.bottleneck import REASONS

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot  # noqa: F401
    HAS_MPL = True
except ImportError:
    HAS_MPL = False


class _FakeSoC:
    def __init__(self):
        self.processor = type('P', (), {})()
        self.processor.superscalar_width = 4
        self.processor.reorder_buffer = type('R', (), {'CAPACITY': 32,
                                                       'n_committed': 0})()
        self.clock = type('C', (), {'n_ticks': 0})()
        self.bottleneck = type('B', (), {})()
        self.bottleneck.counts = OrderedDict((r, 0) for r in REASONS)


class _FakeTracer:
    def __init__(self):
        self.rows = []


def _row(cycle):
    # cycle, committed, fetched, occupancy, correct, incorrect,
    # l1i_acc, l1i_hit, l1d_acc, l1d_hit, bottleneck
    return (cycle, 2, 3, 5, 1, 0, 1, 1, 1, 0, 'throughput')


class TestSeriesHelpers(unittest.TestCase):
    """The sliding-window helpers are pure functions and need no figure."""

    def test_smooth_moving_average(self):
        xs, ys = LivePlot._smooth([1, 2, 3, 4], 2)
        self.assertEqual(xs, [1, 2, 3])
        self.assertEqual(ys, [1.5, 2.5, 3.5])

    def test_smooth_short_series_passthrough(self):
        xs, ys = LivePlot._smooth([1, 2], 5)
        self.assertEqual(ys, [1, 2])

    def test_ratio_series(self):
        xs, ys = LivePlot._ratio_series([1, 1, 1], [2, 2, 0], 2)
        self.assertEqual(xs, [1, 2])
        self.assertEqual(ys, [0.5, 1.0])

    def test_ratio_series_skips_zero_denominator(self):
        xs, ys = LivePlot._ratio_series([1, 1], [0, 0], 2)
        self.assertEqual(xs, [])
        self.assertEqual(ys, [])


@unittest.skipUnless(HAS_MPL, 'matplotlib not installed')
class TestLivePlot(unittest.TestCase):

    def test_redraw_renders_without_error(self):
        soc = _FakeSoC()
        tracer = _FakeTracer()
        plot = LivePlot(soc, tracer, window=10, redraw_interval=1)
        for i in range(10):
            soc.clock.n_ticks = i + 1
            soc.processor.reorder_buffer.n_committed += 1
            soc.bottleneck.counts['throughput'] += 1
            tracer.rows.append(_row(i + 1))
            plot.update()
        self.assertEqual(plot.ax_bn.get_xlim(), (0.0, 1.0))

    def test_window_limits_rows(self):
        soc = _FakeSoC()
        tracer = _FakeTracer()
        plot = LivePlot(soc, tracer, window=4, redraw_interval=1)
        for i in range(10):
            soc.clock.n_ticks = i + 1
            tracer.rows.append(_row(i + 1))
        plot._redraw()
        # Only the most recent window rows are plotted on the IPC series.
        self.assertLessEqual(len(plot.line_occ.get_xdata()), 4)

    def test_empty_trace_is_noop(self):
        soc = _FakeSoC()
        tracer = _FakeTracer()
        plot = LivePlot(soc, tracer, window=10, redraw_interval=1)
        plot._redraw()  # no rows yet; must not raise

    def test_gif_saved(self):
        import os
        import tempfile
        from PIL import Image
        soc = _FakeSoC()
        tracer = _FakeTracer()
        fd, path = tempfile.mkstemp(suffix='.gif')
        os.close(fd)
        try:
            plot = LivePlot(soc, tracer, window=10, redraw_interval=1,
                            gif_path=path, interactive=False)
            for i in range(5):
                soc.clock.n_ticks = i + 1
                soc.processor.reorder_buffer.n_committed += 1
                soc.bottleneck.counts['throughput'] += 1
                tracer.rows.append(_row(i + 1))
                plot.update()
            plot.close()
            image = Image.open(path)
            self.assertEqual(image.format, 'GIF')
            self.assertGreater(image.n_frames, 0)
        finally:
            os.unlink(path)

    def test_gif_frame_cap(self):
        import os
        import tempfile
        soc = _FakeSoC()
        tracer = _FakeTracer()
        fd, path = tempfile.mkstemp(suffix='.gif')
        os.close(fd)
        try:
            plot = LivePlot(soc, tracer, window=10, redraw_interval=1,
                            gif_path=path, interactive=False)
            plot.max_frames = 2
            for i in range(12):
                soc.clock.n_ticks = i + 1
                tracer.rows.append(_row(i + 1))
                plot.update()
            self.assertLessEqual(len(plot._frames), 3)
            self.assertGreater(plot._frame_every, 1)
        finally:
            os.unlink(path)


if __name__ == '__main__':
    unittest.main()
