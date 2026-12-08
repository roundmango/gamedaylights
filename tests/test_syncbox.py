"""Hue Sync Box + the bridge's 'tv' (TV backlight) lights: pause syncing, celebrate, resume. Fakes, no network."""
import io
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from gamedaylights.config import State
from gamedaylights.drivers import hue, syncbox
from gamedaylights.effects import Effect

PAL = {"hue": ((0, 40, 255), (105, 200, 30))}
TD = Effect("touchdown", 1.2, hue=2, sparkle=False, room=4)
PAT = Effect("pat", 1, hue=2, room=1)


def state():
    return State(Path(tempfile.mkdtemp()) / "s.json")


class World:
    """A Sync Box streaming to light 'strip' through the bridge, as the real pair behaves."""

    def __init__(self, syncing=True, on=True):
        self.syncing, self.mode = syncing, "video" if syncing else "passthrough"
        self.lock = threading.Lock()
        self.strip = {"id": "strip", "on": {"on": on}, "dimming": {"brightness": 70},
                      "color": {"xy": {"x": 0.3, "y": 0.3}}, "gradient": {"points": [{"p": 1}], "mode": "x"},
                      "color_temperature": {"mirek_valid": False}, "effects": {"status": "no_effect"}}
        self.box_puts, self.ignored, self.strip_puts = [], 0, []

    def box(self, path, body=None):
        assert path == "execution"
        with self.lock:
            if body is None:
                return {"mode": self.mode, "syncActive": self.syncing}
            self.box_puts.append(body)
            self.syncing = body["syncActive"]
            self.mode = "video" if self.syncing else "passthrough"

    def bridge(self, path, body=None):
        with self.lock:
            if path == "entertainment_configuration":
                return [{"status": "active" if self.syncing else "inactive",
                         "light_services": [{"rid": "strip", "rtype": "light"}]}]
            if path == "light":
                return [dict(self.strip, gradient=self.strip["gradient"], color={"xy": {}})]
            if path == "light/strip":
                if body is None:
                    return [self.strip]
                if self.syncing:
                    self.ignored += 1   # the stream wins: the bridge drops it
                else:
                    self.strip_puts.append(body)
                return []
            return []


def make(world, when="big"):
    box = syncbox.SyncBox({"id": "b", "type": "syncbox", "host": "box", "key": "t", "when": when}, state())
    box.req = world.box
    box.start()
    br = hue.Hue({"id": "h", "type": "hue", "host": "br", "key": "k", "lights": {"strip": "tv"}}, state())
    br.req = world.bridge
    br.start()
    box.take_over()
    br.take_over()
    return box, br


def play(box, br, eff):
    for d in (box, br):   # the engine's order: config order, either is fine
        d.effect(eff, PAL, PAL)


class TestSyncBox(unittest.TestCase):
    def test_pause_celebrate_resume(self):
        w = World()
        box, br = make(w)
        self.assertEqual(br.tv_ids, ["strip"])
        play(box, br, TD)
        time.sleep(0.4)
        self.assertEqual(w.box_puts, [{"syncActive": False}])
        self.assertTrue(box.paused)
        time.sleep(1.8)
        self.assertEqual(w.box_puts, [{"syncActive": False}, {"syncActive": True}])   # resumed
        self.assertFalse(box.paused)
        self.assertEqual(w.ignored, 0)   # nothing was sent while it streamed
        cols = [p for p in w.strip_puts if "gradient" in p and "dimming" not in p]
        self.assertGreaterEqual(len(cols), 2)   # accent, base
        self.assertEqual(w.strip_puts[-1]["gradient"], {"points": [{"p": 1}], "mode": "x"})   # put back

    def test_small_scores_leave_the_tv_alone_by_default(self):
        w = World()
        box, br = make(w)
        play(box, br, PAT)
        time.sleep(0.3)
        self.assertEqual(w.box_puts, [])
        box.when = "scores"
        play(box, br, PAT)
        time.sleep(0.3)
        self.assertEqual(w.box_puts, [{"syncActive": False}])

    def test_without_a_box_the_strip_sits_it_out(self):
        w = World()
        br = hue.Hue({"id": "h", "type": "hue", "host": "br", "key": "k", "lights": {"strip": "tv"}}, state())
        br.req = w.bridge
        br.start()
        br.take_over()
        with mock.patch("gamedaylights.drivers.hue.time.time", side_effect=lambda r=[0]: r.__setitem__(0, r[0] + 1) or r[0]):
            br._tv(TD, PAL, br.gen)
        self.assertEqual(w.strip_puts, [])
        self.assertEqual(w.ignored, 0)

    def test_not_syncing_still_celebrates(self):
        w = World(syncing=False)
        box, br = make(w)
        play(box, br, TD)
        time.sleep(1.8)
        self.assertEqual(w.box_puts, [])   # nothing to pause
        self.assertTrue(w.strip_puts)

    def test_strip_off_is_left_off(self):
        w = World(syncing=False, on=False)
        box, br = make(w)
        play(box, br, TD)
        time.sleep(0.5)
        self.assertEqual(w.strip_puts, [])

    def test_changed_by_hand_is_not_resumed(self):
        w = World()
        box, br = make(w)
        play(box, br, TD)
        time.sleep(0.4)
        w.mode = "powersave"   # TV switched off mid-celebration
        box.release()          # game over
        self.assertEqual(w.box_puts, [{"syncActive": False}])

    def test_back_to_back_scores_one_pause(self):
        w = World()
        box, br = make(w)
        play(box, br, TD)
        time.sleep(0.6)
        play(box, br, TD)
        time.sleep(2.5)
        self.assertEqual(w.box_puts, [{"syncActive": False}, {"syncActive": True}])

    def test_pair(self):
        err = urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b'{"code":16}'))
        with mock.patch.object(syncbox, "http_json", side_effect=err):
            self.assertIsNone(syncbox.pair("box"))
        with mock.patch.object(syncbox, "http_json", return_value={"registrationId": "1", "accessToken": "tok"}) as m:
            self.assertEqual(syncbox.pair("box"), "tok")
            self.assertEqual(m.call_args.args[0], "https://box/api/v1/registrations")

    def test_probe(self):
        with mock.patch.object(syncbox, "http_json", return_value={"deviceType": "HSB2", "name": "TV box"}):
            self.assertEqual(syncbox.probe("box")["name"], "TV box")
        with mock.patch.object(syncbox, "http_json", return_value={"name": "x"}):
            with self.assertRaises(ValueError):
                syncbox.probe("box")


if __name__ == "__main__":
    unittest.main()
