"""Govee lights over the local LAN API (turn on "LAN Control" for the device in the Govee app).

Protocol (Govee's published LAN API):
  scan       JSON to multicast 239.255.255.250:4001, devices answer on UDP 4002
  control    JSON to <device ip>:4003: turn, brightness (1-100), colorwc (rgb or colour temperature)
  devStatus  asked on 4003, answered on 4002: onOff, brightness, color {r,g,b}, colorTemInKelvin
The LAN API sets one colour for the whole device (no per-segment control), so Govee is a scene device,
like a single-colour Hue light. Each device has a role:
  team   team colours while the game is on, flashes on scores
  flash  left alone, except a quick flash in team colours on scores (only if it's on)
Govee devices drop commands sent too quickly, so commands to one device are spaced >= 0.2 s apart.
"""
import json
import socket
import threading
import time

from ..util import log
from .base import SceneDriver

MCAST, SCAN_PORT, LISTEN_PORT, CMD_PORT = "239.255.255.250", 4001, 4002, 4003
MIN_GAP = 0.2


def message(cmd, data):
    return json.dumps({"msg": {"cmd": cmd, "data": data}}).encode()


def color_body(rgb=None, kelvin=0):
    """colorwc data: an RGB colour, or (kelvin > 0) a white colour temperature."""
    r, g, b = (int(max(0, min(255, v))) for v in (rgb or (0, 0, 0)))
    return {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": int(kelvin or 0)}


class LAN:
    """One UDP listener on 4002 shared by every Govee device and by discovery (replies all arrive there)."""
    _inst, _lock = None, threading.Lock()

    @classmethod
    def get(cls):
        with cls._lock:
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        self.ok, self.error = True, None
        try:
            self.sock.bind(("", LISTEN_PORT))
        except OSError as e:   # something else owns 4002: we can still send, but not read status or scan
            self.ok, self.error = False, f"UDP port {LISTEN_PORT} is busy ({e})"
            log("govee:", self.error)
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.out.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        self.cond = threading.Condition()
        self.status = {}   # ip -> (time, data) of the last devStatus reply
        self.scans = {}    # ip -> scan data
        self.last_send = {}
        if self.ok:
            threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while True:
            try:
                buf, addr = self.sock.recvfrom(4096)
                msg = json.loads(buf.decode(errors="replace")).get("msg", {})
            except Exception:
                continue
            data = msg.get("data") or {}
            with self.cond:
                if msg.get("cmd") == "devStatus":
                    self.status[addr[0]] = (time.time(), data)
                elif msg.get("cmd") == "scan":
                    self.scans[data.get("ip") or addr[0]] = data
                self.cond.notify_all()

    def send(self, ip, cmd, data):
        with self.cond:
            wait = self.last_send.get(ip, 0) + MIN_GAP - time.time()
            self.last_send[ip] = time.time() + max(0.0, wait)
        if wait > 0:
            time.sleep(wait)
        self.out.sendto(message(cmd, data), (ip, CMD_PORT))

    def get_status(self, ip, timeout=2.0):
        if not self.ok:
            return None
        asked = time.time()
        for _ in range(2):
            self.send(ip, "devStatus", {})
            end = time.time() + timeout / 2
            with self.cond:
                while time.time() < end:
                    t, data = self.status.get(ip, (0, None))
                    if t >= asked:
                        return data
                    self.cond.wait(end - time.time())
        return None

    def scan(self, timeout=2.0):
        if not self.ok:
            return []
        with self.cond:
            self.scans.clear()
        for _ in range(2):
            try:
                self.out.sendto(message("scan", {"account_topic": "reserve"}), (MCAST, SCAN_PORT))
            except OSError as e:
                log("govee scan:", e)
                return []
            time.sleep(timeout / 2)
        with self.cond:
            return [dict(v, ip=ip) for ip, v in self.scans.items()]


class Govee(SceneDriver):
    type = "govee"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host = cfg["host"]
        self.role = cfg.get("role", "team")
        self.gen, self.flashing, self.home, self.lan = 0, False, None, None

    def cmd(self, cmd, data):
        self.lan.send(self.host, cmd, data)

    def start(self):
        self.lan = LAN.get()
        st = self.lan.get_status(self.host)
        if st is None:
            self.ok = False
            self.error = self.lan.error or "no answer: is LAN Control on for it in the Govee app?"
            log(f"govee {self.host}: unavailable ({self.error})")
            return
        self.ok, self.error = True, None
        log(f"govee {self.host}: {self.role} light, {'on' if st.get('onOff') else 'off'}")

    # ---- take over / give back ----
    @staticmethod
    def snapshot(st):
        c = st.get("color") or {}
        return {"on": bool(st.get("onOff")), "bri": int(st.get("brightness") or 100),
                "rgb": [c.get("r", 255), c.get("g", 255), c.get("b", 255)], "kelvin": int(st.get("colorTemInKelvin") or 0)}

    @staticmethod
    def restore_commands(s):
        """Commands that put the light back as it was saved."""
        out = []
        if s["on"]:
            out += [("turn", {"value": 1}), ("colorwc", color_body(s["rgb"], s["kelvin"])),
                    ("brightness", {"value": max(1, s["bri"])})]
        else:
            out += [("colorwc", color_body(s["rgb"], s["kelvin"])), ("brightness", {"value": max(1, s["bri"])}),
                    ("turn", {"value": 0})]
        return out

    def take_over(self):
        if not self.ok or self.active or self.role != "team":
            return
        if self.saved is None:   # else: never restored (restart mid-game), the saved state is still the real one
            st = self.lan.get_status(self.host)
            if st is None:
                raise RuntimeError(f"{self.name}: no status reply, leaving it alone")
            self.saved = self.snapshot(st)
            log(f"{self.name}: saved")
        self.active = True

    def team(self, palette):
        self.home = palette
        if self.active:
            self.cmd("turn", {"value": 1})
            self.cmd("colorwc", color_body(palette["hue"][0]))
            self.cmd("brightness", {"value": 100})

    def release(self):
        self.gen += 1
        if self.saved and not self.ok:
            return
        if self.saved:
            for c, d in self.restore_commands(self.saved):
                try:
                    self.cmd(c, d)
                except OSError as e:
                    log(f"{self.name}: {e}")
            self.saved = None
            log(f"{self.name}: back to how it was")
        self.active = False

    def interrupt(self):
        self.gen += 1
        if self.active and self.home:
            self.team(self.home)

    # ---- effects ----
    def effect(self, eff, palette, home):
        if not self.ok:
            return
        if self.role == "flash":
            if eff.room and not self.flashing:
                threading.Thread(target=self._flash, args=(eff.room, palette), daemon=True).start()
            return
        if not self.active:
            return
        self.home = home
        self.gen += 1
        threading.Thread(target=self._effect, args=(eff, palette, self.gen), daemon=True).start()

    def _effect(self, eff, palette, gen):
        b, a = palette["hue"]
        live = lambda: gen == self.gen
        end = time.time() + eff.length
        try:
            if eff.pixels == "fade":   # loss: dim
                self.cmd("brightness", {"value": 15})
                return
            for k in range(eff.hue):   # alternate accent / base
                if not live():
                    return
                self.cmd("colorwc", color_body(a if k % 2 == 0 else b))
                time.sleep(0.45)
            if eff.sparkle:   # no sparkle effect on the LAN API: slow pulse in the accent colour instead
                self.cmd("colorwc", color_body(a))
                k = 0
                while time.time() < end and live():
                    self.cmd("brightness", {"value": 100 if k % 2 else 45})
                    k += 1
                    time.sleep(0.8)
            if live() and self.home:
                self.team(self.home)
        except OSError as e:
            log(f"{self.name}: {e}")

    def _flash(self, times, palette):
        """'Flash on scores' role: if it's on, flash team colours, then put it straight back."""
        self.flashing = True
        try:
            st = self.lan.get_status(self.host, timeout=1.0)
            if not st or not st.get("onOff"):
                return
            before = self.snapshot(st)
            b, a = palette["hue"]
            for k in range(times):
                self.cmd("colorwc", color_body(a if k % 2 == 0 else b))
                if k == 0:
                    self.cmd("brightness", {"value": 100})
                time.sleep(0.5)
            for c, d in self.restore_commands(before):
                self.cmd(c, d)
        except Exception as e:
            log(f"{self.name} flash error:", e)
        finally:
            self.flashing = False

    def status(self):
        return dict(super().status(), role=self.role)


def discover(timeout=2.0):
    return [{"type": "govee", "host": d["ip"], "name": "Govee " + str(d.get("sku") or ""),
             "model": d.get("sku", ""), "device": d.get("device", "")} for d in LAN.get().scan(timeout)]


def probe(host):
    st = LAN.get().get_status(host, timeout=1.5)
    if st is None:
        raise RuntimeError("no Govee LAN reply")
    return {"type": "govee", "host": host}   # no name: keep the one from the scan
