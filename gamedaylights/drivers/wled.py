"""WLED: realtime frames over UDP (port 21324, DNRGB / DRGBW protocols).

Each packet carries a timeout: if we stop sending, WLED goes back to whatever it was doing by itself
after a couple of seconds, so a crash never leaves the strip stuck. We still save and restore on/off and
brightness, because we switch the strip on for game time.
"""
import socket

from ..util import http_json, log
from .base import PixelDriver

UDP_PORT = 21324
TIMEOUT_S = 2
DRGBW, DNRGB = 3, 4
DRGBW_MAX, DNRGB_MAX = 367, 489


class WLED(PixelDriver):
    type = "wled"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host = cfg["host"]
        self.port = int(cfg.get("udp_port", UDP_PORT))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rgbw = False

    def default_turns(self, n):
        return 1.0   # a strip: one sweep end to end

    def start(self):
        try:
            info = http_json(f"http://{self.host}/json/info", timeout=4)
            leds = info.get("leds", {})
            n = int(leds.get("count", 0))
            self.rgbw = bool(leds.get("rgbw")) or bool(int(leds.get("lc", 1)) & 0x02)
            self.set_layout(n)
            if not self.cfg.get("name"):
                self.name = info.get("name") or "WLED"
            self.ok, self.error = n > 0, None if n > 0 else "no LEDs configured"
            log(f"wled {self.host}: {n} {'RGBW' if self.rgbw else 'RGB'} LEDs, v{info.get('ver', '?')}")
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"wled {self.host}: unavailable ({self.error})")

    def take_over(self):
        if not self.active:
            if self.saved is None:
                st = http_json(f"http://{self.host}/json/state", timeout=4)
                self.saved = {"on": st.get("on", True), "bri": st.get("bri", 128)}
            if not self.saved["on"]:
                http_json(f"http://{self.host}/json/state", {"on": True}, timeout=4)
            self.active = True

    def release(self):
        if self.saved:
            try:
                http_json(f"http://{self.host}/json/state", {"on": self.saved["on"], "bri": self.saved["bri"]}, timeout=4)
            except Exception as e:
                log(f"{self.name}: could not restore ({e})")
                return
            self.saved = None
        self.active = False

    def keepalive(self):
        pass   # every frame keeps realtime mode alive

    def send(self, colors):
        if self.rgbw and self.n <= DRGBW_MAX:
            data = bytearray((DRGBW, TIMEOUT_S))
            for c in colors:
                data += bytes(c)
            self.sock.sendto(bytes(data), (self.host, self.port))
            return
        for start in range(0, len(colors), DNRGB_MAX):
            data = bytearray((DNRGB, TIMEOUT_S, start >> 8, start & 0xFF))
            for r, g, b, w in colors[start:start + DNRGB_MAX]:
                data += bytes((min(255, r + w), min(255, g + w), min(255, b + w)))
            self.sock.sendto(bytes(data), (self.host, self.port))


def probe(host):
    info = http_json(f"http://{host}/json/info", timeout=3)
    return {"type": "wled", "host": host, "name": info.get("name") or "WLED",
            "leds": info.get("leds", {}).get("count"), "model": "WLED " + str(info.get("ver", ""))}
