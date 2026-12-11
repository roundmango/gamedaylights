"""Philips Hue (bridge CLIP v2 API).

Each light gets a role in the setup wizard:
  team   team colours while the game is on (gradient lights get a team gradient), flashes + sparkle on scores
  flash  left alone, except a quick flash in team colours on scores (only if it is on at the time)
  tv     a TV backlight (lightstrip behind the TV, usually synced to the picture): left alone, but plays the
         whole score effect if it's on, then goes back. While Hue Sync streams to it the bridge ignores us, so
         we wait for a paired Sync Box (drivers/syncbox.py) to pause syncing; if nothing does, it sits it out.
Team lights are saved before the game and put back exactly afterwards.
"""
import threading
import time
import urllib.error

from ..colors import srgb_to_xy
from ..util import http_json, log
from . import syncbox
from .base import SceneDriver


def _api(host, key, path, body=None):
    r = http_json(f"https://{host}/clip/v2/resource/{path}", body, method="PUT" if body is not None else "GET",
                  headers={"hue-application-key": key}, insecure=True)
    return r["data"]


class Hue(SceneDriver):
    type = "hue"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host, self.key = cfg.get("host"), cfg.get("key")
        roles = cfg.get("lights") or {}
        self.team_ids = [i for i, r in roles.items() if r == "team"]
        self.flash_ids = [i for i, r in roles.items() if r == "flash"]
        self.tv_ids = [i for i, r in roles.items() if r == "tv"]
        self.caps = {}   # light id -> {"gradient": bool, "sparkle": bool, "effects": bool}
        self.gen, self.flashing, self.home = 0, False, None
        self.tv_lock = threading.Lock()
        self.party_busy, self.party_saved, self.party_ph = False, None, 0.0
        self.top = max(1, round(100 * float(cfg.get("brightness", 1.0))))   # the brightest we set them (slider)

    def req(self, path, body=None):
        return _api(self.host, self.key, path, body)

    def start(self):
        if not self.key:
            self.ok, self.error = False, "not paired"
            return
        try:
            lights = {l["id"]: l for l in self.req("light")}
            for i in self.team_ids + self.flash_ids + self.tv_ids:
                l = lights.get(i)
                if not l:
                    continue
                fx = (l.get("effects") or {}).get("effect_values") or (l.get("effects") or {}).get("status_values") or []
                self.caps[i] = {"gradient": "gradient" in l, "color": "color" in l, "effects": "effects" in l,
                                "sparkle": "sparkle" in fx, "fx": fx,
                                "modes": (l.get("gradient") or {}).get("mode_values") or []}
            missing = [i for i in self.team_ids + self.flash_ids + self.tv_ids if i not in self.caps]
            self.team_ids = [i for i in self.team_ids if i in self.caps]
            self.flash_ids = [i for i in self.flash_ids if i in self.caps and self.caps[i]["color"]]
            self.tv_ids = [i for i in self.tv_ids if i in self.caps and self.caps[i]["color"]]
            self.ok, self.error = True, (f"{len(missing)} light(s) no longer on the bridge" if missing else None)
            log(f"hue {self.host}: {len(self.team_ids)} team light(s), {len(self.flash_ids)} flash-on-score light(s)"
                + (f", {len(self.tv_ids)} TV backlight(s)" if self.tv_ids else ""))
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"hue {self.host}: unavailable ({self.error})")

    # ---- helpers ----
    def put(self, ids, body_for):
        for n, i in enumerate(ids):
            body = body_for(i, n)
            if body is None:
                continue
            try:
                self.req(f"light/{i}", body)
            except Exception as e:
                log("hue error:", e)

    @staticmethod
    def grad(cols):
        return {"points": [{"color": {"xy": srgb_to_xy(c)}} for c in cols], "mode": "segmented_palette"}

    def look(self, i, n, cols, duration, effect=None):
        """Body that shows cols on light i: a gradient if it can, else one colour (alternating per light)."""
        body = {"dynamics": {"duration": duration}}
        if self.caps[i]["gradient"]:
            body["gradient"] = self.grad(cols)
        else:
            body["color"] = {"xy": srgb_to_xy(cols[n % len(cols)])}
        if self.caps[i]["effects"]:
            body["effects"] = {"effect": effect if (effect and self.caps[i]["sparkle"]) else "no_effect"}
        return body

    # ---- take over / give back ----
    def take_over(self):
        if not self.ok or self.active:
            return
        if self.saved is None:   # else: never restored (restart mid-game), the saved state is still the real one
            saved = {}
            for i in self.team_ids:
                l = self.req(f"light/{i}")[0]
                saved[i] = {"on": l["on"]["on"], "bri": l.get("dimming", {}).get("brightness", 100),
                            "xy": l.get("color", {}).get("xy"),
                            "mirek": (l.get("color_temperature") or {}).get("mirek"),
                            "points": (l.get("gradient") or {}).get("points") or [],
                            "mode": (l.get("gradient") or {}).get("mode"),
                            "effect": (l.get("effects") or {}).get("status", "no_effect")}
            self.saved = saved
            log(f"{self.name}: saved {len(saved)} light(s)")
        self.active = True

    def team(self, palette, duration=400):
        self.home = palette
        if not self.active:
            return
        b, a = palette["hue"]
        self.put(self.team_ids, lambda i, n: dict(self.look(i, n, [b, a, b, a, b], duration),
                                                  on={"on": True}, dimming={"brightness": self.top}))

    def theme(self, look):
        """Between games: the theme's colours on the team lights. Not saved or put back, and on/off and
        brightness are left as they are: switch them off in the Hue app and they stay off."""
        if not self.ok or self.active:
            return
        cols, mode, fx = look
        def body(i, n):
            b = {"dynamics": {"duration": 2000}}
            if self.caps[i]["gradient"]:
                b["gradient"] = {"points": [{"color": {"xy": srgb_to_xy(c)}} for c in cols],
                                 **({"mode": mode} if mode in self.caps[i]["modes"] else {})}
            else:
                b["color"] = {"xy": srgb_to_xy(cols[n % len(cols)])}
            if self.caps[i]["effects"]:
                b["effects"] = {"effect": fx if fx in self.caps[i]["fx"] else "no_effect"}
            return b
        self.put([i for i in self.team_ids if self.caps[i]["color"]], body)

    # ---- music (the visualizer's party) ----
    def music(self, cols, energy, flash=False):
        """About once a second while music plays: team lights (and, with flash, the flash-on-score lights that
        are on) fade over a second to these colours, brighter with louder music, the colours slowly moving round.
        Everything is put back as it was when the music stops (music_end)."""
        if not self.ok or self.active or self.party_busy:
            return
        self.party_busy = True
        threading.Thread(target=self._music, args=(cols, energy, flash), daemon=True).start()

    def _music(self, cols, energy, flash):
        try:
            if self.party_saved is None:   # how they are now, to put back when the music stops
                saved = {}
                for i in self.team_ids + (self.flash_ids if flash else []):
                    l = self.req(f"light/{i}")[0]
                    if l["on"]["on"] or i in self.team_ids:
                        saved[i] = self.snapshot(l)
                self.party_saved = saved
            self.party_ph += 0.25 + 0.75 * energy
            ph, n = int(self.party_ph), len(cols)
            bri = max(1, round((35 + 65 * min(1.0, energy * 1.4)) * self.top / 100))
            dyn = {"duration": 1000}

            def team(i, k):
                b = {"dimming": {"brightness": bri}, "dynamics": dyn}
                if self.caps[i]["gradient"]:
                    b["gradient"] = {"points": [{"color": {"xy": srgb_to_xy(cols[(j + ph) % n])}} for j in range(5)],
                                     **({"mode": "interpolated_palette"} if "interpolated_palette" in self.caps[i]["modes"] else {})}
                else:
                    b["color"] = {"xy": srgb_to_xy(cols[(k + ph) % n])}
                if self.caps[i]["effects"]:
                    b["effects"] = {"effect": "no_effect"}
                return b
            self.put([i for i in self.team_ids if self.caps[i]["color"]], team)
            if flash:
                self.put([i for i in self.party_saved if i not in self.team_ids], lambda i, k: {"color": {"xy": srgb_to_xy(cols[(k + ph + 2) % n])},
                                                                     "dimming": {"brightness": bri}, "dynamics": dyn})
        except Exception as e:
            log("hue music error:", e)
        finally:
            self.party_busy = False

    def music_end(self):
        saved, self.party_saved = self.party_saved, None
        for i, body in (saved or {}).items():
            try:
                self.req(f"light/{i}", dict(body, dynamics={"duration": 1500}))
            except Exception as e:
                log("hue error:", e)

    def release(self):
        self.gen += 1
        if self.saved and not self.ok:
            return   # bridge unreachable: keep what we saved and try again later
        if self.saved:
            for i, s in self.saved.items():
                body = {"dimming": {"brightness": max(s["bri"], 1)}, "dynamics": {"duration": 1000}}
                if self.caps.get(i, {}).get("effects", s["effect"] != "no_effect"):
                    body["effects"] = {"effect": s["effect"] or "no_effect"}
                if s["points"]:
                    body["gradient"] = {"points": s["points"], **({"mode": s["mode"]} if s["mode"] else {})}
                elif s["mirek"]:
                    body["color_temperature"] = {"mirek": s["mirek"]}
                elif s["xy"]:
                    body["color"] = {"xy": s["xy"]}
                try:
                    self.req(f"light/{i}", body)
                    self.req(f"light/{i}", {"on": {"on": s["on"]}})
                except Exception as e:
                    log("hue error:", e)
            self.saved = None
            log(f"{self.name}: lights back to how they were")
        self.active = False

    def interrupt(self):
        self.gen += 1
        if self.active and self.home:
            self.team(self.home)

    # ---- effects ----
    def effect(self, eff, palette, home):
        if not self.ok or not self.active:
            return
        self.home = home
        self.gen += 1
        threading.Thread(target=self._effect, args=(eff, palette, self.gen), daemon=True).start()
        if eff.room:
            threading.Thread(target=self._flash, args=(eff.room, palette), daemon=True).start()
        if self.tv_ids and syncbox.celebrates(eff, "scores"):
            threading.Thread(target=self._tv, args=(eff, palette, self.gen), daemon=True).start()

    def _effect(self, eff, palette, gen):
        live = lambda: gen == self.gen
        end = time.time() + eff.length
        if eff.pixels == "fade":   # loss: dim slowly
            self.put(self.team_ids, lambda i, n: {"dimming": {"brightness": max(1, round(15 * self.top / 100))},
                                                  "dynamics": {"duration": int(eff.length * 1000)}})
            return
        self._show(self.team_ids, eff, palette, live, end)
        if live() and self.home:
            self.team(self.home, duration=1500)   # blend back, don't jump

    def _show(self, ids, eff, palette, live, end):
        b, a = palette["hue"]
        for k in range(eff.hue):   # alternate the whole light between accent and base
            if not live():
                return
            c = a if k % 2 == 0 else b
            self.put(ids, lambda i, n: self.look(i, 0, [c] * 5, 0))
            time.sleep(0.45)
        if eff.sparkle and live():   # then sparkle in the accent colour for the rest of it
            self.put(ids, lambda i, n: self.look(i, n, [a, b, a, b, a], 400, effect="sparkle"))
            while time.time() < end and live():
                time.sleep(0.5)

    def streaming(self, ids):
        """Is Hue Sync (a Sync Box, the TV or PC app) streaming to any of these lights?"""
        for e in self.req("entertainment_configuration"):
            if e.get("status") == "active" and {s["rid"] for s in e.get("light_services") or []} & set(ids):
                return True
        return False

    def _tv(self, eff, palette, gen):
        """TV backlight: the score effect if it's on (once any sync has let go), then back to how it was."""
        with self.tv_lock:   # one at a time: a newer score waits for this one to stop and put the lights back
            if gen == self.gen:
                self._tv_show(eff, palette, gen)

    def _tv_show(self, eff, palette, gen):
        try:
            t0 = time.time()
            end = t0 + min(eff.length, syncbox.MAX_PAUSE)
            while self.streaming(self.tv_ids):   # a paired Sync Box pauses it for us within a second or two
                if time.time() > t0 + 4:
                    log(f"{self.name}: Hue Sync is running on the TV backlight, so it sits this one out")
                    return
                time.sleep(0.3)
            before = {}
            for i in self.tv_ids:
                l = self.req(f"light/{i}")[0]
                if l["on"]["on"]:
                    before[i] = self.snapshot(l)
            if not before:
                return
            ids = list(before)
            self._show(ids, eff, palette, lambda: gen == self.gen, end)
            for i, body in before.items():
                self.req(f"light/{i}", body)
        except Exception as e:
            log("hue tv backlight error:", e)

    @staticmethod
    def snapshot(l):
        """A PUT body that puts light l back as it is now."""
        body = {"dimming": {"brightness": max((l.get("dimming") or {}).get("brightness", 100), 1)},
                "dynamics": {"duration": 800}}
        ct, g = l.get("color_temperature") or {}, l.get("gradient") or {}
        if g.get("points"):
            body["gradient"] = {"points": g["points"], **({"mode": g["mode"]} if g.get("mode") else {})}
        elif ct.get("mirek_valid") and ct.get("mirek"):
            body["color_temperature"] = {"mirek": ct["mirek"]}
        elif (l.get("color") or {}).get("xy"):
            body["color"] = {"xy": l["color"]["xy"]}
        if "effects" in l:
            body["effects"] = {"effect": (l["effects"] or {}).get("status", "no_effect")}
        return body

    def _flash(self, times, palette):
        """'Flash on scores' lights that are on: a quick flash in team colours, then straight back."""
        if self.flashing:
            return
        self.flashing = True
        try:
            b, a = palette["hue"]
            before = {}
            for i in self.flash_ids:
                l = self.req(f"light/{i}")[0]
                if l["on"]["on"]:
                    ct = l.get("color_temperature") or {}
                    before[i] = {"dimming": {"brightness": l["dimming"]["brightness"]}, "dynamics": {"duration": 600},
                                 **({"color_temperature": {"mirek": ct["mirek"]}} if ct.get("mirek_valid")
                                    else {"color": {"xy": l["color"]["xy"]}})}
            for k in range(times):
                for i in before:
                    self.req(f"light/{i}", {"color": {"xy": srgb_to_xy(a if k % 2 == 0 else b)},
                                            "dimming": {"brightness": self.top}, "dynamics": {"duration": 0}})
                time.sleep(0.5)
            for i, body in before.items():
                self.req(f"light/{i}", body)
        except Exception as e:
            log("hue flash error:", e)
        finally:
            self.flashing = False

    def status(self):
        return dict(super().status(), team_lights=len(self.team_ids), flash_lights=len(self.flash_ids),
                    tv_lights=len(self.tv_ids))


# ---- setup wizard helpers ----
def probe(host):
    c = http_json(f"https://{host}/api/0/config", timeout=3, insecure=True)
    return {"type": "hue", "host": host, "name": c.get("name") or "Hue bridge", "model": c.get("modelid", ""),
            "bridge_id": c.get("bridgeid", "")}


def pair(host, app_name="gamedaylights"):
    """One attempt. Returns the app key, or None if the link button hasn't been pressed yet."""
    r = http_json(f"https://{host}/api", {"devicetype": f"{app_name}#server", "generateclientkey": True},
                  method="POST", insecure=True)[0]
    if "success" in r:
        return r["success"]["username"]
    if r.get("error", {}).get("type") == 101:
        return None
    raise RuntimeError(r.get("error", {}).get("description", "pairing failed"))


def list_lights(host, key):
    """Lights with their room, for the role picker."""
    lights = _api(host, key, "light")
    rooms = {}
    for r in _api(host, key, "room"):
        for c in r.get("children", []):
            rooms[c["rid"]] = r["metadata"]["name"]
    synced = set()   # lights in a Hue Sync (entertainment) area: likely behind the TV
    try:
        for e in _api(host, key, "entertainment_configuration"):
            synced |= {s["rid"] for s in e.get("light_services") or []}
    except Exception:
        pass
    out = []
    for l in lights:
        out.append({"id": l["id"], "name": l["metadata"]["name"], "room": rooms.get(l["owner"]["rid"], ""),
                    "gradient": "gradient" in l, "color": "color" in l, "on": l["on"]["on"], "sync": l["id"] in synced})
    return sorted(out, key=lambda l: (l["room"] or "~", l["name"]))


def identify(host, key, light_id):
    try:
        _api(host, key, f"light/{light_id}", {"identify": {"action": "identify"}})
    except urllib.error.HTTPError:   # older firmware: blink it instead
        _api(host, key, f"light/{light_id}", {"alert": {"action": "breathe"}})
