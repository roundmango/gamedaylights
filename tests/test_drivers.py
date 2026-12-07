"""Govee and Nanoleaf drivers: wire formats and save/restore, with fake transports (no network)."""
import json
import struct
import tempfile
import time
import unittest
from pathlib import Path

from gamedaylights.config import State
from gamedaylights.drivers import govee, nanoleaf
from gamedaylights.effects import Effect

PAL = {"hue": ((0, 40, 255), (105, 200, 30))}


def state():
    return State(Path(tempfile.mkdtemp()) / "s.json")


class FakeSock:
    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((data, addr))


class FakeLAN:
    def __init__(self, status=None):
        self.cmds, self.status, self.error = [], status, None

    def send(self, ip, cmd, data):
        self.cmds.append((ip, cmd, data))

    def get_status(self, ip, timeout=2.0):
        return self.status


class TestNanoleaf(unittest.TestCase):
    def test_frame_v2(self):
        b = nanoleaf.frame_bytes([10, 513], [(1, 2, 3, 0), (250, 0, 0, 10)])
        self.assertEqual(b[:2], b"\x00\x02")
        self.assertEqual(b[2:10], struct.pack(">HBBBBH", 10, 1, 2, 3, 0, 1))
        self.assertEqual(b[10:18], struct.pack(">HBBBBH", 513, 255, 10, 10, 0, 1))   # white folded, clipped
        self.assertEqual(len(b), 2 + 8 * 2)

    def test_layout_skips_unlit_and_normalises(self):
        pos = [{"panelId": 1, "x": 0, "y": 0, "shapeType": 7}, {"panelId": 2, "x": 100, "y": 50, "shapeType": 7},
               {"panelId": 3, "x": 50, "y": 100, "shapeType": 7}, {"panelId": 0, "x": 999, "y": 999, "shapeType": 12}]
        ids, y, a = nanoleaf.layout_from_positions(pos)
        self.assertEqual(ids, [1, 2, 3])
        self.assertEqual(y, [0.0, 0.5, 1.0])
        self.assertAlmostEqual(a[1], 0.999)
        self.assertTrue(all(0 <= v < 1 for v in a))

    def test_save_and_restore(self):
        d = nanoleaf.Nanoleaf({"id": "n", "type": "nanoleaf", "host": "10.0.0.5", "key": "tok"}, state())
        calls = []

        def req(path, body=None, method=None):
            calls.append((path, body))
            return {"state": {"on": {"value": False}, "brightness": {"value": 40}},
                    "effects/select": "Northern Lights"}.get(path)
        d.req = req
        d.take_over()
        self.assertEqual(d.saved, {"on": False, "bri": 40, "effect": "Northern Lights"})
        self.assertIn(("state", {"on": {"value": True}}), calls)
        self.assertEqual(calls[-1][1]["write"]["animType"], "extControl")
        calls.clear()
        d.release()
        self.assertEqual(calls, [("effects", {"select": "Northern Lights"}), ("state", {"brightness": {"value": 40}}),
                                 ("state", {"on": {"value": False}})])
        self.assertIsNone(d.saved)

    def test_ext_control_effect_not_saved(self):
        d = nanoleaf.Nanoleaf({"id": "n", "type": "nanoleaf", "host": "10.0.0.5", "key": "tok"}, state())
        d.req = lambda path, body=None, method=None: {"state": {"on": {"value": True}, "brightness": {"value": 80}},
                                                      "effects/select": "*ExtControl*"}.get(path)
        d.take_over()
        self.assertIsNone(d.saved["effect"])

    def test_send(self):
        d = nanoleaf.Nanoleaf({"id": "n", "type": "nanoleaf", "host": "10.0.0.5", "key": "tok"}, state())
        d.sock, d.ids, d.n = FakeSock(), [7, 8], 2
        d.frame([(255, 0, 0, 0), (0, 255, 0, 0)])
        data, addr = d.sock.sent[0]
        self.assertEqual(addr, ("10.0.0.5", 60222))
        self.assertEqual(data[:2], b"\x00\x02")


class TestGovee(unittest.TestCase):
    def test_messages(self):
        m = json.loads(govee.message("colorwc", govee.color_body((300, 10, -5))))
        self.assertEqual(m, {"msg": {"cmd": "colorwc", "data": {"color": {"r": 255, "g": 10, "b": 0}, "colorTemInKelvin": 0}}})
        self.assertEqual(govee.color_body(None, 2700)["colorTemInKelvin"], 2700)

    def test_snapshot_and_restore(self):
        st = {"onOff": 1, "brightness": 60, "color": {"r": 1, "g": 2, "b": 3}, "colorTemInKelvin": 3000}
        s = govee.Govee.snapshot(st)
        self.assertEqual(s, {"on": True, "bri": 60, "rgb": [1, 2, 3], "kelvin": 3000})
        cmds = govee.Govee.restore_commands(s)
        self.assertEqual(cmds[0], ("turn", {"value": 1}))
        self.assertEqual(cmds[1][1]["colorTemInKelvin"], 3000)
        off = govee.Govee.restore_commands(dict(s, on=False))
        self.assertEqual(off[-1], ("turn", {"value": 0}))   # off last, after colour + brightness

    def driver(self, status, role="team"):
        d = govee.Govee({"id": "g", "type": "govee", "host": "10.0.0.9", "role": role}, state())
        d.lan = FakeLAN(status)
        d.ok = True
        return d

    def test_take_over_team_and_release(self):
        d = self.driver({"onOff": 0, "brightness": 30, "color": {"r": 9, "g": 9, "b": 9}, "colorTemInKelvin": 0})
        d.take_over()
        self.assertTrue(d.active)
        d.team(PAL)
        self.assertEqual([c for _, c, _ in d.lan.cmds], ["turn", "colorwc", "brightness"])
        self.assertEqual(d.lan.cmds[1][2]["color"], {"r": 0, "g": 40, "b": 255})
        d.lan.cmds.clear()
        d.release()
        self.assertEqual(d.lan.cmds[-1][1:], ("turn", {"value": 0}))
        self.assertFalse(d.active)

    def test_no_status_means_hands_off(self):
        d = self.driver(None)
        with self.assertRaises(RuntimeError):
            d.take_over()
        self.assertFalse(d.active)

    def test_effect_alternates_then_home(self):
        d = self.driver({"onOff": 1, "brightness": 100, "color": {}, "colorTemInKelvin": 0})
        d.take_over()
        d.lan.cmds.clear()
        d.effect(Effect("field_goal", 1, hue=2), PAL, PAL)
        time.sleep(1.4)
        colours = [data["color"]["g"] for _, c, data in d.lan.cmds if c == "colorwc"]
        self.assertEqual(colours[:3], [200, 40, 40])   # accent, base, then back to team base

    def test_flash_role_only_flashes_when_on(self):
        d = self.driver({"onOff": 0, "brightness": 100, "color": {}, "colorTemInKelvin": 0}, role="flash")
        d.take_over()
        self.assertFalse(d.active)   # flash lights are never taken over
        d.effect(Effect("touchdown", 1, room=2), PAL, PAL)
        time.sleep(0.3)
        self.assertEqual(d.lan.cmds, [])   # it was off: left alone

    def test_rate_limit(self):
        lan = govee.LAN.__new__(govee.LAN)   # no real sockets
        import threading
        lan.cond, lan.last_send, lan.out = threading.Condition(), {}, FakeSock()
        t0 = time.time()
        for _ in range(3):
            lan.send("10.0.0.9", "turn", {"value": 1})
        self.assertGreaterEqual(time.time() - t0, 2 * govee.MIN_GAP - 0.02)
        self.assertEqual(lan.out.sent[0][1], ("10.0.0.9", 4003))


if __name__ == "__main__":
    unittest.main()
