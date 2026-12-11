"""The music visualizer: bars from band levels."""
import unittest

from gamedaylights.effects import BAND_COLOURS, Bars, visualizer


class Lay:
    def __init__(self, n=400):
        self.n = n
        self.y = [i / (n - 1) for i in range(n)]
        self.a = [(i * 0.618) % 1 for i in range(n)]


class TestVisualizer(unittest.TestCase):
    def test_bars_rise_fast_fall_smooth_peak_hangs(self):
        b = Bars()
        b.step([1.0] * 8, 0.03)
        self.assertGreater(b.level[0], 0.5)
        for _ in range(5):
            b.step([0.0] * 8, 0.03)
        self.assertGreater(b.level[0], 0.1)   # falls back smoothly
        self.assertGreater(b.peak[0], b.level[0])   # peak dot hangs above

    def test_frame(self):
        lay, b = Lay(), Bars()
        b.level = [0.5] * 8
        f = visualizer(lay, b, 5.0)
        self.assertEqual(len(f), lay.n)
        low = [c for c, y in zip(f, lay.y) if y < 0.3]
        high = [c for c, y in zip(f, lay.y) if y > 0.7]
        self.assertGreater(min(max(c[:3]) for c in low), 200)   # inside the bars: full colour
        self.assertTrue(all(0 < max(c[:3]) < 30 for c in high))   # above: a dim glow, never black
        used = {tuple(round(v / max(c[:3]) * 255) for v in c[:3]) for c in low}
        self.assertEqual(len(used), 8)   # all eight bands show

    def test_beat_lifts_the_glow(self):
        lay, b = Lay(), Bars()
        quiet = max(visualizer(lay, b, 5.0)[-1][:3])
        kick = max(visualizer(lay, b, 0.0)[-1][:3])
        self.assertGreater(kick, quiet * 3)


if __name__ == "__main__":
    unittest.main()
