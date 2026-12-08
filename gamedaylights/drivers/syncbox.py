"""Philips Hue Play HDMI Sync Box (local API v1, https://<box>/api/v1).

The box streams the TV picture to the lights behind the TV, and while it does the Hue bridge ignores every
other command for them. So on a score we pause syncing, the bridge's "TV backlight" lights play the
celebration (drivers/hue.py waits for the stream to let go), then syncing resumes where it was.
"""
import base64
import os
import threading
import time
import urllib.error

from ..util import http_json, log
from .base import SceneDriver

MAX_PAUSE = 20   # seconds: never hold the picture sync off longer than this, even for a win


def _api(host, key, path, body=None, timeout=5):
    return http_json(f"https://{host}/api/v1/{path}", body, method="PUT" if body is not None else "GET",
                     headers={"Authorization": f"Bearer {key}"} if key else None, timeout=timeout, insecure=True)


def big(eff):
    """Touchdowns, goals, home runs, wins: the ones worth taking the TV lights for."""
    return eff.pixels in ("touchdown", "victory") or eff.room >= 3


def celebrates(eff, when="big"):
    if eff.pixels == "fade" or not (eff.hue or eff.sparkle):
        return False
    return big(eff) if when == "big" else bool(eff.room or big(eff))


class SyncBox(SceneDriver):
    type = "syncbox"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host, self.key = cfg.get("host"), cfg.get("key")
        self.when = cfg.get("when") or "big"   # "big" | "scores"
        self.gen, self.paused, self.lock = 0, False, threading.Lock()

    def req(self, path, body=None):
        return _api(self.host, self.key, path, body)

    def start(self):
        if not self.key:
            self.ok, self.error = False, "not paired"
            return
        try:
            ex = self.req("execution")
            self.ok, self.error = True, None
            log(f"sync box {self.host}: {ex.get('mode')}, syncing {'on' if ex.get('syncActive') else 'off'}")
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"sync box {self.host}: unavailable ({self.error})")

    def take_over(self):
        self.active = True   # nothing to save: we only ever pause syncing, and always resume it

    def release(self):
        self.resume()
        self.active = False

    def interrupt(self):
        self.resume()

    def effect(self, eff, palette, home):
        if not self.ok or not self.active or not celebrates(eff, self.when):
            return
        with self.lock:
            self.gen += 1
            gen = self.gen
        threading.Thread(target=self._pause, args=(min(eff.length, MAX_PAUSE), gen), daemon=True).start()

    def _pause(self, length, gen):
        try:
            if not self.paused:
                if not self.req("execution").get("syncActive"):
                    return   # not syncing (TV off, or just watching without it): nothing to do
                self.req("execution", {"syncActive": False})
                self.paused = True
                log(f"{self.name}: sync paused for the celebration")
            time.sleep(length + 0.5)
            if gen == self.gen:   # a newer score keeps it paused and resumes it itself
                self.resume()
        except Exception as e:
            log(f"{self.name} error:", e)

    def resume(self):
        with self.lock:
            self.gen += 1
            if not self.paused:
                return
            self.paused = False
        try:
            ex = self.req("execution")
            if ex.get("mode") == "passthrough":   # still how we left it (not switched off or changed by hand)
                self.req("execution", {"syncActive": True})
                log(f"{self.name}: sync back on")
        except Exception as e:
            log(f"{self.name}: couldn't resume sync:", e)

    def status(self):
        return dict(super().status(), paused=self.paused)


# ---- setup wizard helpers ----
def probe(host):
    d = _api(host, None, "device", timeout=3)
    if not str(d.get("deviceType", "")).startswith("HSB"):
        raise ValueError("not a Hue Sync Box")
    return {"type": "syncbox", "host": host, "name": d.get("name") or "Hue Sync Box"}


def pair(host, app_name="gamedaylights"):
    """One attempt. The access token, or None until the box's button has been held for 3 seconds."""
    body = {"appName": app_name, "instanceName": "server",
            "appSecret": base64.b64encode(os.urandom(16)).decode()}
    try:
        r = http_json(f"https://{host}/api/v1/registrations", body, method="POST", insecure=True)
    except urllib.error.HTTPError as e:
        if e.code == 400:   # {"code": 16, "message": "Invalid State"}: button not held yet
            return None
        raise
    return r.get("accessToken")
