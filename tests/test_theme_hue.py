"""Hue team lights following the tree's theme between games."""
import tempfile
import unittest
from pathlib import Path

from gamedaylights.config import State
from gamedaylights.drivers import hue
from gamedaylights.effects import THEME_HUE, THEMES

FESTAVIA = {"id": "f", "on": {"on": True}, "dimming": {"brightness": 40}, "color": {"xy": {}},
            "gradient": {"points": [], "mode_values": ["interpolated_palette", "random_pixelated", "segmented_palette"]},
            "effects": {"effect_values": ["no_effect", "candle", "fire", "sparkle", "glisten", "prism"]}}
BULB = {"id": "b", "on": {"on": False}, "dimming": {"brightness": 80}, "color": {"xy": {}}}


def driver():
    d = hue.Hue({"id": "h", "type": "hue", "host": "br", "key": "k", "lights": {"f": "team", "b": "team", "x": "flash"}},
                State(Path(tempfile.mkdtemp()) / "s.json"))
    d.puts = []
    d.req = lambda path, body=None: (d.puts.append((path, body)) if body is not None else [FESTAVIA, BULB])
    d.start()
    return d


class TestThemeHue(unittest.TestCase):
    def test_every_theme_has_a_hue_look(self):
        self.assertEqual(set(THEME_HUE), set(THEMES))
        for cols, mode, fx in THEME_HUE.values():
            self.assertEqual(len(cols), 5)
            self.assertIn(mode, FESTAVIA["gradient"]["mode_values"])
            self.assertIn(fx, (None, "candle", "fire", "prism", "sparkle", "glisten"))

    def test_theme_colours_without_touching_on_or_brightness(self):
        d = driver()
        d.theme(THEME_HUE["x_fire"])
        bodies = dict(d.puts)
        f, b = bodies["light/f"], bodies["light/b"]
        self.assertEqual(len(f["gradient"]["points"]), 5)
        self.assertEqual(f["gradient"]["mode"], "interpolated_palette")
        self.assertEqual(f["effects"], {"effect": "fire"})
        self.assertIn("xy", b["color"])
        for body in (f, b):
            self.assertNotIn("on", body)
            self.assertNotIn("dimming", body)
        self.assertIsNone(d.saved)   # nothing saved: not a take-over

    def test_left_alone_during_a_game(self):
        d = driver()
        d.active = True
        d.theme(THEME_HUE["x_candy"])
        self.assertEqual(d.puts, [])


if __name__ == "__main__":
    unittest.main()
