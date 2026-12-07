"""Nanoleaf panels (Light Panels, Canvas, Shapes, Elements, Lines) over the local OpenAPI.

  pairing    hold the power button 5-7 s until the lights flash, then POST /api/v1/new -> auth_token
  streaming  PUT /effects {"write": {"command": "display", "animType": "extControl", "extControlVersion": "v2"}},
             then UDP frames to port 60222 (v2: nPanels u16, then per panel: id u16, r, g, b, w, transition u16)
Each panel is one "pixel". Its position in the layout gives its height (y) and, from left to right, its
angle (a), so the animations sweep across the wall. Shapes without lights (controllers, connectors) are skipped.
Saved and restored: on/off, brightness and the effect that was playing.
"""
import socket
import struct
import urllib.error

from ..util import http_json, log
from .base import PixelDriver

API_PORT, UDP_PORT = 16021, 60222
# shapeType ids with no LEDs: 1 Rhythm module, 12 Shapes controller, 16 Lines connector,
# 19 Lines controller cap, 20 power connector (from Nanoleaf's OpenAPI docs)
NO_LIGHT = {1, 12, 16, 19, 20}


def base_url(host):
    return f"http://{host}:{API_PORT}/api/v1"


def frame_bytes(ids, colors, transition=1):
    """v2 external-control frame. colors are (r, g, b, w); transition in 100 ms units."""
    out = bytearray(struct.pack(">H", len(ids)))
    for pid, (r, g, b, w) in zip(ids, colors):
        out += struct.pack(">HBBBBH", pid, min(255, r + w), min(255, g + w), min(255, b + w), 0, transition)
    return bytes(out)


def layout_from_positions(positions):
    """positionData -> (panel ids, y[], a[]): y = height 0..1, a = left-to-right 0..1."""
    lit = [p for p in positions if int(p.get("shapeType", 0)) not in NO_LIGHT]
    if not lit:
        return [], [], []
    xs, ys = [p["x"] for p in lit], [p["y"] for p in lit]
    nx = lambda v, lo, hi: (v - lo) / ((hi - lo) or 1)
    ids = [int(p["panelId"]) for p in lit]
    y = [nx(p["y"], min(ys), max(ys)) for p in lit]
    a = [nx(p["x"], min(xs), max(xs)) * 0.999 for p in lit]
    return ids, y, a


class Nanoleaf(PixelDriver):
    type = "nanoleaf"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host, self.key = cfg.get("host"), cfg.get("key")
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ids = []

    def req(self, path, body=None, method=None):
        return http_json(f"{base_url(self.host)}/{self.key}/{path}", body,
                         method=method or ("PUT" if body is not None else "GET"), timeout=4)

    def start(self):
        if not self.key:
            self.ok, self.error = False, "not paired"
            return
        try:
            info = self.req("")
            pos = (((info.get("panelLayout") or {}).get("layout") or {}).get("positionData")) or []
            self.ids, self.y, self.a = layout_from_positions(pos)
            self.n = len(self.ids)
            if not self.cfg.get("name"):
                self.name = info.get("name") or "Nanoleaf"
            self.ok, self.error = self.n > 0, None if self.n else "no panels found"
            log(f"nanoleaf {self.host}: {self.n} panels, {info.get('model', '?')} fw {info.get('firmwareVersion', '?')}")
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"nanoleaf {self.host}: unavailable ({self.error})")

    def ext_control(self):
        self.req("effects", {"write": {"command": "display", "animType": "extControl", "extControlVersion": "v2"}})

    def take_over(self):
        if not self.active:
            if self.saved is None:
                st = self.req("state")
                try:
                    eff = self.req("effects/select")
                except Exception:
                    eff = None
                # "*ExtControl*", "*Dynamic*", "*Solid*" are not effects we can select again
                self.saved = {"on": bool((st.get("on") or {}).get("value", True)),
                              "bri": int((st.get("brightness") or {}).get("value", 100)),
                              "effect": eff if isinstance(eff, str) and not eff.startswith("*") else None}
                log(f"{self.name}: saved ({self.saved['effect'] or 'no effect'})")
            if not self.saved["on"]:
                self.req("state", {"on": {"value": True}})
            self.active = True
        self.ext_control()

    def release(self):
        if self.saved:
            try:
                for path, body in self.restore_requests(self.saved):
                    self.req(path, body)
                log(f"{self.name}: back to how it was")
            except Exception as e:
                log(f"{self.name}: could not restore ({e})")
                return
            self.saved = None
        self.active = False

    @staticmethod
    def restore_requests(s):
        out = []
        if s.get("effect"):
            out.append(("effects", {"select": s["effect"]}))
        out.append(("state", {"brightness": {"value": s["bri"]}}))
        out.append(("state", {"on": {"value": s["on"]}}))
        return out

    def keepalive(self):
        self.ext_control()

    def send(self, colors):
        self.sock.sendto(frame_bytes(self.ids, colors), (self.host, UDP_PORT))


# ---- setup wizard helpers ----
def pair(host):
    """One attempt. Returns the auth token, or None until the power button has been held 5-7 s."""
    try:
        r = http_json(f"{base_url(host)}/new", {}, method="POST", timeout=4)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None
        raise
    return (r or {}).get("auth_token")


def probe(host):
    """Nanoleaf answers on port 16021; without a token every API path is 401/403/404."""
    try:
        http_json(f"{base_url(host)}/x", timeout=2)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return {"type": "nanoleaf", "host": host}   # no name: keep the one from mDNS
    raise RuntimeError("not a Nanoleaf")
