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

    def test_unreachable_and_refused_say_why(self):
        import urllib.error, io
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out")):
            with self.assertRaisesRegex(ConnectionError, "can't reach the Sonos at 10.0.0.5"):
                sonos.api("10.0.0.5", "players/local/info")
        err = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"errorCode": "ERROR_UNSUPPORTED_CLIP_TYPE"}'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaisesRegex(RuntimeError, "ERROR_UNSUPPORTED_CLIP_TYPE"):
                sonos.api("10.0.0.5", "players/local/info")

    def test_discovery_names_and_drops_clipless(self):
        def probe(ip):
            if ip == "10.0.0.9":
                raise ValueError("this Sonos can't play sound clips")
            return {"name": "Living Room (Arc)", "player": "RINCON_1"}
        class Sock:
            n = 0
            def __init__(self, *a): pass
            def settimeout(self, t): pass
            def setsockopt(self, *a): pass
            def sendto(self, *a): pass
            def close(self): pass
            def recvfrom(self, n):
                Sock.n += 1
                if Sock.n <= 2:
                    return b"", (["10.0.0.5", "10.0.0.9"][Sock.n - 1], 1900)
                raise sonos.socket.timeout()
        with mock.patch.object(sonos.socket, "socket", Sock), mock.patch.object(sonos, "probe", probe):
            found = sonos.discover(0.3)
        self.assertEqual(found, [{"type": "sonos", "host": "10.0.0.5", "name": "Living Room (Arc)"}])


class TestSoundEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"GAMEDAYLIGHTS_DATA": self.tmp.name, "PORT": "8471"})
        self.env.start()
        sounds.ensure()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def engine(self, sound):
        from gamedaylights.engine import Engine
        e = Engine.__new__(Engine)
        e.cfg = {"sound": sound}
        sp = mock.Mock(id="s", type="sonos", host="10.0.0.5", ok=True)
        e.speakers = [sp]
        return e, sp

    def test_blank_address_is_worked_out(self):
        e, sp = self.engine({"on": True, "url": ""})
        with mock.patch("gamedaylights.engine.local_ip", return_value="10.0.0.2") as lip:
            self.assertTrue(e.play_sound("horn"))
        lip.assert_called_with("10.0.0.5")
        sp.play.assert_called_once_with("http://10.0.0.2:8471/sounds/horn.wav")
        e.cfg["sound"]["url"] = "http://192.168.1.20:8080/"
        self.assertEqual(e.sound_url("horn", sp), "http://192.168.1.20:8080/sounds/horn.wav")

    def test_sounds_off_is_logged(self):
        e, sp = self.engine({"on": False, "url": ""})
        e.status = {"game": None}
        with mock.patch("gamedaylights.engine.log") as log:
            e.sound(LEAGUES["nfl"], "td", LEAGUES["nfl"].effect("td"))
        sp.play.assert_not_called()
        self.assertIn("Play sounds", log.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
