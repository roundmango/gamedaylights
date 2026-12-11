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
        b.step([1.0] * 8, 0.03)
        self.assertGreater(b.level[0], 0.5)   # up in a couple of frames
        for _ in range(5):
            b.step([0.0] * 8, 0.03)
        self.assertGreater(b.level[0], 0.1)   # falls back smoothly
        self.assertGreater(b.peak[0], b.level[0])   # peak dot hangs above

    def test_frame(self):
        lay, b = Lay(), Bars()
        b.level = [0.5] * 8
        f = visualizer(lay, b, 5.0, "spectrum")
        self.assertEqual(len(f), lay.n)
        low = [c for c, y in zip(f, lay.y) if y < 0.3]
        high = [c for c, y in zip(f, lay.y) if y > 0.7]
        self.assertGreater(min(max(c[:3]) for c in low), 200)   # inside the bars: full colour
        self.assertTrue(all(0 < max(c[:3]) < 30 for c in high))   # above: a dim glow, never black
        used = {tuple(round(v / max(c[:3]) * 255) for v in c[:3]) for c in low}
        self.assertEqual(len(used), 8)   # all eight bands show

    def test_beat_lifts_the_glow(self):
        lay, b = Lay(), Bars()
        quiet = max(visualizer(lay, b, 5.0, "spectrum")[-1][:3])
        kick = max(visualizer(lay, b, 0.08, "spectrum")[-1][:3])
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


class TestAlbum(unittest.TestCase):
    def test_metadata_items(self):
        import base64
        from gamedaylights.airplay import parse_items
        t = base64.b64encode("Song Name".encode()).decode()
        buf = (b"<item><type>636f7265</type><code>6d696e6d</code><length>9</length>\n<data encoding=\"base64\">\n"
               + t.encode() + b"</data></item>\n<item><type>73736e63</type><code>6d64656e</code><length>0</length></item>"
               + b"<item><type>73736e63</type>")
        items, rest = parse_items(buf)
        self.assertEqual(items[0], ("core", "minm", b"Song Name"))
        self.assertEqual(items[1][:2], ("ssnc", "mden"))
        self.assertEqual(rest, b"<item><type>73736e63</type>")

    def test_album_colours(self):
        import io
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("no Pillow")
        from gamedaylights.airplay import album_colours
        im = Image.new("RGB", (100, 100), (10, 10, 10))   # mostly black cover, a blue block and a little orange
        im.paste((30, 60, 200), (0, 0, 60, 60))
        im.paste((230, 120, 20), (70, 70, 90, 90))
        b = io.BytesIO()
        im.save(b, "JPEG")
        cols = album_colours(b.getvalue())
        self.assertEqual(len(cols), 5)
        self.assertEqual(max(range(3), key=lambda i: cols[0][i]), 2)   # blue first (biggest)
        self.assertTrue(any(c[0] > 200 and c[2] < 100 for c in cols))   # the orange is in there
        self.assertIsNone(album_colours(b"not an image"))

    def test_band_colours_and_album_swirl(self):
        from gamedaylights.effects import BAND_COLOURS, Bars, band_colours, visualizer
        self.assertEqual(band_colours(None), BAND_COLOURS)
        bc = band_colours([(255, 0, 0), (0, 0, 255)])
        self.assertEqual(bc[0], (255, 0, 0, 0))
        self.assertEqual(bc[-1], (0, 0, 255, 0))
        b = Bars()
        b.level = [0.6] * 8
        f = visualizer(Lay(), b, 5.0, "rainbow", 1.0, {}, None, [(255, 0, 0), (0, 0, 255)])
        self.assertTrue(all(c[1] < 1 for c in f))   # only reds, blues and blends: no green from the rainbow


class TestSmooth(unittest.TestCase):
    def test_smooth_styles_dont_flicker_on_jittery_input(self):
        import random
        from gamedaylights.effects import Bars, visualizer
        random.seed(1)
        lay = Lay(250)
        for style in ("glow", "waves"):
            b, st, prev, worst = Bars(), {}, None, 0.0
            for k in range(120):   # 30 fps, levels jumping around every frame like a raw analyser
                b.step([random.random() for _ in range(8)], 1 / 30)
                f = visualizer(lay, b, (k % 15) / 30, style, 100 + k / 30, st, None, [(255, 100, 0), (0, 80, 255)])
                if prev and k > 30:
                    worst = max(worst, max(abs(x - y) for c, d in zip(f, prev) for x, y in zip(c, d)))
                prev = f
            self.assertLess(worst, 45, style)   # a frame never jumps more than ~18% on any LED channel
