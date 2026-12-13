import unittest
from collections import OrderedDict

from procsim.cli.live_plot import LivePlot
from procsim.core.bottleneck import REASONS

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot  # noqa: F401
    HAS_MPL = True
except ImportError:
    HAS_MPL = False


class _FakeRob:
    CAPACITY = 32

    def __init__(self):
        self.n_committed = 0
        self.n_branch_correct = 0
        self.n_branch_incorrect = 0
        self.current_queue = {}


class _FakeCache:
    def __init__(self):
        self.n_accesses = 0
        self.n_hits = 0


class _FakeFetch:
    def __init__(self):
        self.n_instructions_fetched = 0


class _FakeSoC:
    def __init__(self):
        self.processor = type('P', (), {})()
        self.processor.superscalar_width = 4
        self.processor.reorder_buffer = _FakeRob()
        self.processor.fetch = _FakeFetch()
        self.processor.l1i = _FakeCache()
        self.processor.l1d = _FakeCache()
        self.clock = type('C', (), {'n_ticks': 0})()
        self.bottleneck = type('B', (), {})()
        self.bottleneck.counts = OrderedDict((r, 0) for r in REASONS)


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

    def test_update_samples_deltas(self):
        soc = _FakeSoC()
        plot = LivePlot(soc, window=10, redraw_interval=1000)
        for i in range(5):
            soc.clock.n_ticks = i + 1
            soc.processor.reorder_buffer.n_committed += 2
            soc.processor.fetch.n_instructions_fetched += 3
            soc.processor.reorder_buffer.current_queue = {j: j
                                                          for j in range(i)}
            plot.update()
        self.assertEqual(list(plot.committed), [2] * 5)
        self.assertEqual(list(plot.fetched), [3] * 5)
        self.assertEqual(list(plot.occupancy), [0, 1, 2, 3, 4])

    def test_window_is_bounded(self):
        soc = _FakeSoC()
        plot = LivePlot(soc, window=4, redraw_interval=1000)
        for i in range(10):
            soc.clock.n_ticks = i + 1
            soc.processor.reorder_buffer.n_committed += 1
            plot.update()
        self.assertEqual(len(plot.committed), 4)
        self.assertEqual(list(plot.cycles), [7, 8, 9, 10])

    def test_redraw_renders_without_error(self):
        soc = _FakeSoC()
        plot = LivePlot(soc, window=10, redraw_interval=1)
        for i in range(10):
            soc.clock.n_ticks = i + 1
            soc.processor.reorder_buffer.n_committed += 1
            soc.processor.l1i.n_accesses += 1
            soc.processor.l1i.n_hits += 1
            soc.bottleneck.counts['throughput'] += 1
            plot.update()
        self.assertEqual(plot.ax_bn.get_xlim(), (0.0, 1.0))


if __name__ == '__main__':
    unittest.main()
