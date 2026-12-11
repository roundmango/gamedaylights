"""Hue lights joining the music: slow fades to the colours, put back afterwards."""
import tempfile
import time
import unittest
from pathlib import Path

from gamedaylights.config import State
from gamedaylights.drivers import hue

FESTAVIA = {"id": "f", "on": {"on": True}, "dimming": {"brightness": 40}, "color": {"xy": {"x": 0.3, "y": 0.3}},
            "gradient": {"points": [{"color": {"xy": {"x": 0.5, "y": 0.4}}}], "mode": "segmented_palette",
                         "mode_values": ["interpolated_palette", "segmented_palette"]},
            "color_temperature": {}, "effects": {"status": "no_effect", "effect_values": ["no_effect", "sparkle"]}}
LAMP_ON = {"id": "l1", "on": {"on": True}, "dimming": {"brightness": 80}, "color": {"xy": {"x": 0.45, "y": 0.41}},
           "color_temperature": {"mirek": 366, "mirek_valid": True}}
LAMP_OFF = dict(LAMP_ON, id="l2", on={"on": False})


def driver():
    lights = {l["id"]: l for l in (FESTAVIA, LAMP_ON, LAMP_OFF)}
    d = hue.Hue({"id": "h", "type": "hue", "host": "br", "key": "k",
                 "lights": {"f": "team", "l1": "flash", "l2": "flash"}}, State(Path(tempfile.mkdtemp()) / "s.json"))
    d.puts = []

    def req(path, body=None):
        if body is not None:
            d.puts.append((path, body))
            return []
        return list(lights.values()) if path == "light" else [lights[path.split("/")[1]]]
    d.req = req
    d.start()
    return d


def wait(d):
    for _ in range(100):
        if not d.party_busy:
            return
        time.sleep(0.01)


class TestHueMusic(unittest.TestCase):
    def test_party_and_put_back(self):
        d = driver()
        cols = [(255, 0, 0), (0, 0, 255), (0, 255, 0)]
        d.music(cols, 0.8, flash=True)
        wait(d)
        bodies = dict(d.puts)
        self.assertEqual(set(bodies), {"light/f", "light/l1"})   # the lamp that's off stays off
        self.assertEqual(len(bodies["light/f"]["gradient"]["points"]), 5)
        self.assertEqual(bodies["light/f"]["dynamics"], {"duration": 1000})   # smooth: a 1 s fade
        self.assertNotIn("on", bodies["light/l1"])
        d.puts.clear()
        d.music_end()
        back = dict(d.puts)
        self.assertEqual(back["light/l1"]["color_temperature"], {"mirek": 366})
        self.assertEqual(back["light/f"]["gradient"]["mode"], "segmented_palette")
        self.assertIsNone(d.party_saved)

    def test_team_only_leaves_lamps_alone(self):
        d = driver()
        d.music([(255, 0, 0)], 0.5, flash=False)
        wait(d)
        self.assertEqual({p for p, _ in d.puts}, {"light/f"})

    def test_brightness_slider_caps_it(self):
        d = driver()
        d.top = 50
        d.music([(255, 0, 0)], 1.0, flash=False)
        wait(d)
        self.assertEqual(dict(d.puts)["light/f"]["dimming"]["brightness"], 50)

    def test_not_during_a_game(self):
        d = driver()
        d.active = True
        d.music([(255, 0, 0)], 0.5, flash=True)
        self.assertEqual(d.puts, [])
