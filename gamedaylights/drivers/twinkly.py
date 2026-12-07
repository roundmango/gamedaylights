"""Twinkly: realtime frames over UDP (port 7777) after logging in to the local xled API."""
import base64
import os
import socket
import urllib.error

from ..util import http_json, log
from .base import PixelDriver

UDP_PORT = 7777


def _ver(s):
    try:
        return tuple(int(x) for x in s.split(".")[:3])
    except ValueError:
        return (0, 0, 0)


class Twinkly(PixelDriver):
    type = "twinkly"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host = cfg["host"]
        self.token, self.raw = None, None
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_version, self.rgbw = 3, True

    # ---- xled HTTP API ----
    def api(self, path, body=None, auth=True):
        for attempt in (1, 2):
            h = {"X-Auth-Token": self.token} if auth else {}
            try:
                return http_json(f"http://{self.host}/xled/v1/{path}", body, headers=h)
            except urllib.error.HTTPError as e:
                if e.code == 401 and auth and attempt == 1:
                    self.login()
                    continue
                raise

    def login(self):
        ch = base64.b64encode(os.urandom(32)).decode()
        r = http_json(f"http://{self.host}/xled/v1/login", {"challenge": ch})
        self.token = r["authentication_token"]
        self.raw = base64.b64decode(self.token)
        self.api("verify", {"challenge-response": r["challenge-response"]})

    def start(self):
        try:
            g = self.api("gestalt", auth=False)
            self.login()
            n = int(g["number_of_led"])
            self.rgbw = g.get("led_profile", "RGBW").upper() == "RGBW"
            try:
                fw = self.api("fw/version", auth=False).get("version", "")
            except Exception:
                fw = ""
            v = _ver(fw)
            self.udp_version = 3 if v >= (2, 4, 14) or not fw else 2 if v >= (2, 3, 8) else 1
            coords = None
            if not (self.cfg.get("layout") or {}).get("override"):
                try:
                    lay = self.api("led/layout/full").get("coordinates") or []
                    coords = [(p["x"], p["y"], p.get("z", 0)) for p in lay]
                except Exception:
                    pass
            self.set_layout(n, coords)
            if not self.cfg.get("name"):
                self.name = g.get("device_name") or "Twinkly"
            self.ok, self.error = True, None
            log(f"twinkly {self.host}: {n} {'RGBW' if self.rgbw else 'RGB'} LEDs, fw {fw or '?'}, "
                f"{'mapped' if coords and len(coords) == n else 'spiral'} layout")
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"twinkly {self.host}: unavailable ({self.error})")

    # ---- take over / give back ----
    def take_over(self):
        if not self.active:
            if self.saved is None:
                m = self.api("led/mode")["mode"]
                # already "rt" means we were driving it before a restart and nothing was saved: fall back to movie
                self.saved = {"mode": "movie" if m == "rt" else m}
                log(f"{self.name}: saved mode {self.saved['mode']}")
            self.active = True
        self.realtime()

    def release(self):
        if self.saved:
            try:
                self.api("led/mode", {"mode": self.saved["mode"]})
                log(f"{self.name}: back to {self.saved['mode']}")
            except Exception as e:
                log(f"{self.name}: could not restore mode ({e})")
                return
            self.saved = None
        self.active = False

    def realtime(self):
        self.api("led/mode", {"mode": "rt"})

    def keepalive(self):
        self.realtime()

    def send(self, colors):
        data = bytearray()
        if self.rgbw:
            for r, g, b, w in colors:
                data += bytes((w, r, g, b))
        else:
            for r, g, b, w in colors:
                data += bytes((min(255, r + w), min(255, g + w), min(255, b + w)))
        if self.udp_version == 3:
            for i, off in enumerate(range(0, len(data), 900)):
                self.sock.sendto(b"\x03" + self.raw + b"\x00\x00" + bytes((i,)) + data[off:off + 900],
                                 (self.host, UDP_PORT))
        elif self.udp_version == 2:
            self.sock.sendto(b"\x02" + self.raw + b"\x00" + bytes(data), (self.host, UDP_PORT))
        else:
            self.sock.sendto(b"\x01" + self.raw + bytes((min(self.n, 255),)) + bytes(data), (self.host, UDP_PORT))


def probe(host):
    """Details for the setup wizard (no login needed)."""
    g = http_json(f"http://{host}/xled/v1/gestalt", timeout=3)
    return {"type": "twinkly", "host": host, "name": g.get("device_name") or "Twinkly",
            "leds": g.get("number_of_led"), "model": g.get("product_code", "")}
