import os
import tempfile
import unittest
import wave
from unittest import mock

from gamedaylights import sounds
from gamedaylights.drivers import sonos
from gamedaylights.leagues import LEAGUES


class TestSounds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"GAMEDAYLIGHTS_DATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_builtins_are_valid_wavs(self):
        sounds.ensure()
        for k in sounds.BUILTIN:
            p = sounds.path_for(k)
            with wave.open(str(p)) as w:
                self.assertEqual(w.getframerate(), sounds.RATE)
                secs = w.getnframes() / w.getframerate()
                self.assertTrue(0.5 < secs < 8, (k, secs))

    def test_categories(self):
        nfl = LEAGUES["nfl"]
        cat = {k: sounds.category(k, nfl.effect(k)) for k in ("td", "fg", "pat", "kickoff", "flag", "opp_td", "win", "loss")}
        self.assertEqual(cat, {"td": "big", "fg": "small", "pat": None, "kickoff": "start", "flag": "flag",
                               "opp_td": "opp", "win": "win", "loss": None})
        self.assertEqual(sounds.category("goal", LEAGUES["nhl"].effect("goal")), "big")
        for c, (_, default) in sounds.CATEGORIES.items():   # every default is a real sound
            self.assertTrue(default is None or default in sounds.BUILTIN, c)

    def test_upload_names_are_safe(self):
        self.assertEqual(sounds.safe_name("../../Seahawks TD.mp3"), "Seahawks_TD.mp3")
        with self.assertRaises(ValueError):
            sounds.safe_name("config.json")
        self.assertIsNone(sounds.path_for("custom/../../config.json"))
        self.assertIsNone(sounds.path_for("custom/missing.mp3"))
        self.assertIsNone(sounds.path_for("nonsense"))


class TestSonos(unittest.TestCase):
    def test_probe_needs_audio_clips(self):
        info = {"playerId": "RINCON_1", "device": {"name": "Living Room", "modelDisplayName": "Arc",
                                                   "capabilities": ["PLAYBACK", "AUDIO_CLIP"]}}
        with mock.patch.object(sonos, "api", return_value=info):
            self.assertEqual(sonos.probe("10.0.0.5")["player"], "RINCON_1")
        info["device"]["capabilities"] = ["PLAYBACK"]
        with mock.patch.object(sonos, "api", return_value=info), self.assertRaises(ValueError):
            sonos.probe("10.0.0.5")

    def test_play_sends_a_clip(self):
        d = sonos.Sonos({"id": "s", "type": "sonos", "host": "10.0.0.5", "player": "RINCON_1", "volume": 55}, None)
        with mock.patch.object(sonos, "api") as api:
            d._play("http://10.0.0.2:8080/sounds/horn.wav", None)
        path, body = api.call_args[0][1], api.call_args[0][2]
        self.assertEqual(path, "players/RINCON_1/audioClip")
        self.assertEqual((body["streamUrl"], body["volume"], body["clipType"]),
                         ("http://10.0.0.2:8080/sounds/horn.wav", 55, "CUSTOM"))


if __name__ == "__main__":
    unittest.main()
