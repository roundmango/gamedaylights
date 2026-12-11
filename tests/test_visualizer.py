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


class TestAirPlay(unittest.TestCase):
    def test_fft_matches_dft(self):
        import cmath, math
        from gamedaylights.airplay import fft
        x = [math.sin(i * 0.7) + 0.3 * math.cos(i * 2.1) for i in range(16)]
        dft = [sum(x[n] * cmath.exp(-2j * math.pi * k * n / 16) for n in range(16)) for k in range(16)]
        for a, b in zip(fft(x), dft):
            self.assertAlmostEqual(a, b, places=9)

    def test_bass_and_treble_land_in_their_bands(self):
        import array, math
        from gamedaylights import airplay
        an, t, r = airplay.Analyser(), 0, None
        for k in range(60):
            pcm = array.array("h", [0] * (airplay.HOP * 2))
            for i in range(airplay.HOP):
                v = 8000 * math.sin(2 * math.pi * 60 * (t + i) / 44100) + 3000 * math.sin(2 * math.pi * 2000 * (t + i) / 44100)
                pcm[2 * i] = pcm[2 * i + 1] = int(v)
            t += airplay.HOP
            an.feed(pcm)
            r = an.analyse(k / 30)
        bands = r[2]
        self.assertGreater(bands[0], 0.8)
        self.assertGreater(bands[6], 0.8)
        self.assertLess(bands[3], 0.3)

    def test_silence_is_ignored(self):
        import array
        from gamedaylights import airplay
        an = airplay.Analyser()
        an.feed(array.array("h", [0] * 8000))
        self.assertIsNone(an.analyse(0))


if __name__ == "__main__":
    unittest.main()


class TestStyles(unittest.TestCase):
    def test_every_style_draws_a_full_frame_over_time(self):
        from gamedaylights.effects import VISUALIZERS, Bars, visualizer
        lay, b = Lay(250), Bars()
        base = [(100, 50, 0, 0)] * lay.n
        for style in VISUALIZERS:
            st = {}
            for k in range(30):
                b.step([0.8 if (k + i) % 3 else 0.2 for i in range(8)], 0.033)
                f = visualizer(lay, b, (k % 10) * 0.05, style, 100 + k * 0.033, st, base)
                self.assertEqual(len(f), lay.n, style)
                for c in f:
                    self.assertEqual(len(c), 4)
                    self.assertTrue(all(0 <= v <= 255.001 for v in c), (style, c))
            self.assertTrue(any(max(c[:3]) > 30 for c in f), style)   # it lights up with music
