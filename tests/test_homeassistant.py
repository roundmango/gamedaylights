"""Home Assistant driver against a fake Home Assistant REST API (no real lights)."""
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from gamedaylights.config import State
from gamedaylights.drivers import homeassistant as ha
from gamedaylights.effects import COMMON, Effect

TOKEN = "good-token"


def light(state, mode=None, modes=("hs", "color_temp"), **attrs):
    a = dict(supported_color_modes=list(modes), color_mode=mode, friendly_name=attrs.pop("name", "x"), **attrs)
    return {"state": state, "attributes": a}


class FakeHA:
    def __init__(self):
        self.lights = {
            "light.lamp": light("on", "color_temp", brightness=200, color_temp_kelvin=2700, name="Lamp"),
            "light.strip": light("off", None, name="Strip"),
            "light.bulb": light("on", "hs", brightness=120, hs_color=[30, 80], name="Bulb"),
            "light.white": light("on", "color_temp", modes=("color_temp",), brightness=90, name="White only"),
        }
        self.calls = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, obj, code=200, raw=False):
                b = obj.encode() if raw else json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def authed(self):
                if self.headers.get("Authorization") != "Bearer " + TOKEN:
                    self.send({"message": "401: Unauthorized"}, 401)
                    return False
                return True

            def do_GET(self):
                if self.path == "/manifest.json":
                    return self.send({"name": "Home Assistant", "short_name": "Assistant"})
                if not self.authed():
                    return
                if self.path == "/api/":
                    return self.send({"message": "API running."})
                if self.path == "/api/states":
                    return self.send([dict(v, entity_id=k) for k, v in fake.lights.items()]
                                     + [{"entity_id": "sensor.t", "state": "1", "attributes": {}}])
                self.send({}, 404)

            def do_POST(self):
                if not self.authed():
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/template":
                    return self.send("light.lamp\tLiving room\nlight.strip\t\n", raw=True)
                service = self.path.rsplit("/", 1)[-1]
                fake.calls.append((service, body))
                if service == "play_media":
                    return self.send([])
                ids = body["entity_id"] if isinstance(body["entity_id"], list) else [body["entity_id"]]
                for i in ids:
                    st = fake.lights[i]
                    st["state"] = "on" if service == "turn_on" else "off"
                    for k in ("brightness", "rgb_color", "hs_color", "color_temp_kelvin"):
                        if k in body:
                            st["attributes"][k] = body[k]
                            if k != "brightness":
                                st["attributes"]["color_mode"] = {"rgb_color": "rgb", "hs_color": "hs",
                                                                  "color_temp_kelvin": "color_temp"}[k]
                self.send([])

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.host = f"http://127.0.0.1:{self.srv.server_port}"


class TestHomeAssistant(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHA()
        self.state = State(Path(tempfile.mkdtemp()) / "state.json")

    def tearDown(self):
        self.fake.srv.shutdown()

    def driver(self, lights):
        d = ha.HomeAssistant({"id": "h", "type": "homeassistant", "host": self.fake.host, "key": TOKEN,
                              "lights": lights}, self.state)
        d.start()
        return d

    def test_base_url(self):
        self.assertEqual(ha.base_url("192.168.1.5"), "http://192.168.1.5:8123")
        self.assertEqual(ha.base_url("homeassistant.local:8123"), "http://homeassistant.local:8123")
        self.assertEqual(ha.base_url("https://ha.example.com/"), "https://ha.example.com")
        self.assertEqual(ha.base_url("supervisor"), "http://supervisor/core")

    def test_setup_helpers(self):
        self.assertEqual(ha.probe(self.fake.host)["type"], "homeassistant")
        ha.check_token(self.fake.host, TOKEN)
        with self.assertRaises(Exception):
            ha.check_token(self.fake.host, "wrong")
        lights = {l["id"]: l for l in ha.list_lights(self.fake.host, TOKEN)}
        self.assertEqual(set(lights), {"light.lamp", "light.strip", "light.bulb", "light.white"})
        self.assertEqual(lights["light.lamp"]["room"], "Living room")
        self.assertFalse(lights["light.white"]["color"])

    def test_game_saves_and_restores(self):
        d = self.driver({"light.lamp": "team", "light.strip": "team", "light.white": "team"})
        self.assertTrue(d.ok)
        self.assertEqual(sorted(d.team_ids), ["light.lamp", "light.strip"])   # white-only light left out
        d.take_over()
        d.team({"hue": [(0, 34, 68), (105, 190, 40)]})
        L = self.fake.lights
        self.assertEqual(L["light.strip"]["state"], "on")
        self.assertEqual(L["light.lamp"]["attributes"]["color_mode"], "rgb")
        d.release()
        self.assertEqual(L["light.lamp"]["state"], "on")
        self.assertEqual(L["light.lamp"]["attributes"]["color_temp_kelvin"], 2700)
        self.assertEqual(L["light.lamp"]["attributes"]["brightness"], 200)
        self.assertEqual(L["light.strip"]["state"], "off")
        self.assertIsNone(self.state["saved"].get("h"))

    def test_effect_and_flash(self):
        d = self.driver({"light.lamp": "team", "light.bulb": "flash"})
        d.take_over()
        pal = {"hue": [(0, 34, 68), (105, 190, 40)]}
        d.team(pal)
        n = len(self.fake.calls)
        d.effect(Effect("touchdown", 3, hue=4, sparkle=True, room=4, label="TD"), pal, pal)
        time.sleep(5)
        self.assertGreater(len(self.fake.calls), n + 3)
        bulb = self.fake.lights["light.bulb"]["attributes"]
        self.assertEqual((bulb["hs_color"], bulb["brightness"]), ([30, 80], 120))   # flashed, then put back
        d.effect(COMMON["loss"], pal, pal)
        d.release()


if __name__ == "__main__":
    unittest.main()


class TestHomeAssistantSpeakers(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHA()
        self.fake.lights["media_player.living_room"] = {"state": "playing", "attributes": {
            "friendly_name": "Living Room", "supported_features": ha.ANNOUNCE | 512}}
        self.fake.lights["media_player.kitchen_nest"] = {"state": "idle", "attributes": {
            "friendly_name": "Kitchen Nest", "supported_features": 512}}
        self.fake.lights["media_player.gone"] = {"state": "unavailable", "attributes": {}}

    def tearDown(self):
        self.fake.srv.shutdown()

    def test_list_and_play(self):
        sp = {s["id"]: s for s in ha.list_speakers(self.fake.host, TOKEN)}
        self.assertEqual(set(sp), {"media_player.living_room", "media_player.kitchen_nest"})
        self.assertTrue(sp["media_player.living_room"]["announce"])
        self.assertFalse(sp["media_player.kitchen_nest"]["announce"])
        state = State(Path(tempfile.mkdtemp()) / "state.json")
        d = ha.HomeAssistant({"id": "h", "type": "homeassistant", "host": self.fake.host, "key": TOKEN, "lights": {},
                              "speakers": ["media_player.living_room", "media_player.kitchen_nest", "media_player.old"],
                              "volume": 50}, state)
        d.start()
        self.assertTrue(d.plays_sound)
        self.assertEqual(d.speaker_ids, ["media_player.living_room", "media_player.kitchen_nest"])
        d._play("http://10.0.0.2:8080/sounds/horn.wav", None)
        plays = [b for s, b in self.fake.calls if s == "play_media"]
        over = next(b for b in plays if b.get("announce"))
        plain = next(b for b in plays if not b.get("announce"))
        self.assertEqual((over["entity_id"], over["extra"]["volume"]), (["media_player.living_room"], 0.5))
        self.assertEqual(plain["entity_id"], ["media_player.kitchen_nest"])
        self.assertEqual(plain["media_content_id"], "http://10.0.0.2:8080/sounds/horn.wav")
