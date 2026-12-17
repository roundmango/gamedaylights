"""Any light Home Assistant controls (Zigbee, Z-Wave, Matter, Hue, LIFX ...), through its REST API.

Inside the Home Assistant add-on it needs no setup: the Supervisor hands the add-on a token
(SUPERVISOR_TOKEN, enabled by `homeassistant_api: true` in the add-on config). Anywhere else it needs the
Home Assistant URL and a long-lived access token (your profile page in Home Assistant, at the bottom).

Like Hue, each light gets a role:
  team   team colours while the game is on, flashes on scores
  flash  left alone, except a quick flash in team colours on scores (only if it is on at the time)
Speakers: any media_player picked in "speakers" plays the game-day sounds (Sonos, Google Cast, HomePod via
AirPlay, Echo via Alexa Media ...). Ones that support announcements play it over what's on, which dips
and comes back; the rest stop, play the sound and don't resume.
Commands go Home Assistant -> Zigbee/Z-Wave radio -> light, which is far slower than a LAN light, so effects
here are simple: colour swaps and a slow pulse, never animations. Team lights are saved before the game and
put back exactly afterwards (colour mode, colour, brightness, on/off).
"""
import json
import os
import threading
import time
import urllib.request

from ..util import USER_AGENT, http_json, log
from .base import SceneDriver

SUPERVISOR = "supervisor"           # host value meaning "the Home Assistant this add-on runs in"
SUPERVISOR_URL = "http://supervisor/core"
COLOR_MODES = {"hs", "xy", "rgb", "rgbw", "rgbww"}
ANNOUNCE = 1048576                  # MediaPlayerEntityFeature.MEDIA_ANNOUNCE
STEP = 0.6                          # seconds between colour swaps: Zigbee needs the breathing room
# what to send back for each colour mode (attribute in the state -> same name in light.turn_on)
RESTORE_ATTR = {"hs": "hs_color", "xy": "xy_color", "rgb": "rgb_color", "rgbw": "rgbw_color",
                "rgbww": "rgbww_color", "color_temp": "color_temp_kelvin"}


def in_addon():
    return bool(os.environ.get("SUPERVISOR_TOKEN"))


def base_url(host):
    """'supervisor', '192.168.1.5', 'homeassistant.local:8123' or a full URL -> the API base URL."""
    host = (host or "").strip().rstrip("/")
    if host == SUPERVISOR:
        return SUPERVISOR_URL
    if host.startswith(("http://", "https://")):   # a full URL: use it as given
        return host
    return "http://" + host + ("" if ":" in host else ":8123")


class API:
    def __init__(self, host, token):
        self.url = base_url(host)
        self.token = os.environ.get("SUPERVISOR_TOKEN", "") if host == SUPERVISOR else token

    def _h(self):
        return {"Authorization": "Bearer " + (self.token or "")}

    def get(self, path, timeout=5):
        return http_json(self.url + "/api/" + path, headers=self._h(), timeout=timeout)

    def call(self, service, body, timeout=5, domain="light"):
        return http_json(self.url + f"/api/services/{domain}/" + service, body, method="POST", headers=self._h(),
                         timeout=timeout)

    def template(self, tpl):
        """/api/template answers in plain text, not JSON."""
        req = urllib.request.Request(self.url + "/api/template", data=json.dumps({"template": tpl}).encode(),
                                     headers=dict(self._h(), **{"User-Agent": USER_AGENT, "Content-Type": "application/json"}),
                                     method="POST")
        with urllib.request.urlopen(req, timeout=5) as f:
            return f.read().decode()

    def lights(self):
        return {s["entity_id"]: s for s in self.get("states") if s["entity_id"].startswith("light.")}

    def players(self):
        return {s["entity_id"]: s for s in self.get("states") if s["entity_id"].startswith("media_player.")}


def can_color(st):
    return bool(COLOR_MODES & set((st.get("attributes") or {}).get("supported_color_modes") or []))


def snapshot(st):
    """What to put back later: on/off, brightness and the colour in the light's current colour mode."""
    a = st.get("attributes") or {}
    mode = a.get("color_mode")
    attr = RESTORE_ATTR.get(mode)
    return {"on": st.get("state") == "on", "bri": a.get("brightness"),
            "attr": attr, "value": a.get(attr) if attr else None, "effect": a.get("effect")}


def restore_calls(entity, s):
    """[(service, body)] that put a light back as saved. A light that was off gets its old colour back first
    (so it comes on as it used to, next time), then goes off."""
    body = {"entity_id": entity, "transition": 1}
    if s.get("bri"):
        body["brightness"] = s["bri"]
    if s.get("attr") and s.get("value") is not None:
        body[s["attr"]] = s["value"]
    calls = []
    if s["on"] or len(body) > 2:
        calls.append(("turn_on", body))
    if not s["on"]:
        calls.append(("turn_off", {"entity_id": entity}))
    return calls


class HomeAssistant(SceneDriver):
    type = "homeassistant"

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.api = API(cfg.get("host"), cfg.get("key"))
        roles = cfg.get("lights") or {}
        self.team_ids = [i for i, r in roles.items() if r == "team"]
        self.flash_ids = [i for i, r in roles.items() if r == "flash"]
        self.gen, self.flashing, self.home = 0, False, None
        self.speaker_ids = list(cfg.get("speakers") or [])
        self.announce = set()      # speakers that play over what's on
        self.volume = int(cfg.get("volume", 40))

    @property
    def plays_sound(self):
        return bool(self.speaker_ids)

    def play(self, url, volume=None):
        threading.Thread(target=self._play, args=(url, volume), daemon=True).start()

    def _play(self, url, volume):
        vol = max(0, min(100, int(volume if volume is not None else self.volume))) / 100
        over = [i for i in self.speaker_ids if i in self.announce]
        rest = [i for i in self.speaker_ids if i not in self.announce]
        for ids, announce in ((over, True), (rest, False)):
            if not ids:
                continue
            body = {"entity_id": ids, "media_content_id": url, "media_content_type": "music"}
            if announce:
                body.update(announce=True, extra={"volume": vol})
            try:
                self.api.call("play_media", body, domain="media_player")
                log(f"home assistant: playing {url} on {', '.join(ids)}")
            except Exception as e:
                log(f"home assistant: couldn't play {url.rsplit('/', 1)[-1]} on {', '.join(ids)}: {e}")

    def start(self):
        if not self.api.token:
            self.ok, self.error = False, "no access token"
            return
        try:
            lights = self.api.lights()
            missing = [i for i in self.team_ids + self.flash_ids if i not in lights]
            self.team_ids = [i for i in self.team_ids if i in lights and can_color(lights[i])]
            self.flash_ids = [i for i in self.flash_ids if i in lights and can_color(lights[i])]
            if self.speaker_ids:
                players = self.api.players()
                missing += [i for i in self.speaker_ids if i not in players]
                self.speaker_ids = [i for i in self.speaker_ids if i in players]
                self.announce = {i for i in self.speaker_ids
                                 if int((players[i].get("attributes") or {}).get("supported_features") or 0) & ANNOUNCE}
            self.ok, self.error = True, (f"{len(missing)} light(s)/speaker(s) no longer in Home Assistant" if missing else None)
            log(f"home assistant: {len(self.team_ids)} team light(s), {len(self.flash_ids)} flash-on-score light(s)"
                + (f", {len(self.speaker_ids)} speaker(s)" if self.speaker_ids else ""))
        except Exception as e:
            self.ok, self.error = False, f"{type(e).__name__}: {e}"
            log(f"home assistant {self.api.url}: unavailable ({self.error})")

    # ---- helpers ----
    def on(self, ids, rgb, bri=255, transition=0.0, split=None):
        """Turn lights on in a colour. split: a second colour for every other light (a two-colour look)."""
        groups = [(ids[0::2], rgb), (ids[1::2], split)] if split else [(ids, rgb)]
        for g, c in groups:
            if not g:
                continue
            try:
                self.api.call("turn_on", {"entity_id": g, "rgb_color": [int(max(0, min(255, v))) for v in c],
                                          "brightness": int(bri), "transition": transition})
            except Exception as e:
                log("home assistant error:", e)

    # ---- take over / give back ----
    def take_over(self):
        if not self.ok or self.active:
            return
        if self.saved is None:   # else: never restored (restart mid-game), the saved state is still the real one
            lights = self.api.lights()
            self.saved = {i: snapshot(lights[i]) for i in self.team_ids if i in lights}
            log(f"{self.name}: saved {len(self.saved)} light(s)")
        self.active = True

    def team(self, palette, transition=0.5):
        self.home = palette
        if not self.active:
            return
        b, a = palette["hue"]
        self.on(self.team_ids, b, transition=transition, split=a)

    def release(self):
        self.gen += 1
        if self.saved and not self.ok:
            return   # unreachable: keep what we saved and try again later
        if self.saved:
            for i, s in self.saved.items():
                for service, body in restore_calls(i, s):
                    try:
                        self.api.call(service, body)
                    except Exception as e:
                        log("home assistant error:", e)
            self.saved = None
            log(f"{self.name}: lights back to how they were")
        self.active = False

    def interrupt(self):
        self.gen += 1
        if self.active and self.home:
            self.team(self.home)

    # ---- effects ----
    def effect(self, eff, palette, home):
        if not self.ok:
            return
        if eff.room and self.flash_ids and not self.flashing:
            threading.Thread(target=self._flash, args=(eff.room, palette), daemon=True).start()
        if not self.active or not self.team_ids:
            return
        self.home = home
        self.gen += 1
        threading.Thread(target=self._effect, args=(eff, palette, self.gen), daemon=True).start()

    def _effect(self, eff, palette, gen):
        b, a = palette["hue"]
        live = lambda: gen == self.gen
        end = time.time() + eff.length
        if eff.pixels == "fade":   # loss: dim slowly
            self.on(self.team_ids, b, bri=40, transition=min(eff.length, 10))
            return
        for k in range(max(2, eff.hue // 2)):   # alternate accent / base (fewer swaps than LAN lights)
            if not live():
                return
            self.on(self.team_ids, a if k % 2 == 0 else b)
            time.sleep(STEP)
        if eff.sparkle:   # then a slow pulse in the team colours for the rest of it
            k = 0
            while time.time() < end and live():
                self.on(self.team_ids, a, bri=255 if k % 2 else 110, transition=0.8, split=b)
                k += 1
                time.sleep(1.2)
        if live() and self.home:
            self.team(self.home, transition=1.5)   # blend back, don't jump

    def _flash(self, times, palette):
        """'Flash on scores' lights that are on: a quick flash in team colours, then straight back."""
        self.flashing = True
        try:
            lights = self.api.lights()
            before = {i: snapshot(lights[i]) for i in self.flash_ids if i in lights and lights[i]["state"] == "on"}
            if not before:
                return
            b, a = palette["hue"]
            for k in range(max(2, times // 2)):
                self.on(list(before), a if k % 2 == 0 else b)
                time.sleep(STEP)
            for i, s in before.items():
                for service, body in restore_calls(i, s):
                    self.api.call(service, dict(body, transition=0.5))
        except Exception as e:
            log("home assistant flash error:", e)
        finally:
            self.flashing = False

    def status(self):
        return dict(super().status(), team_lights=len(self.team_ids), flash_lights=len(self.flash_ids))


# ---- setup wizard helpers ----
AREAS_TPL = "{% for s in states.light %}{{ s.entity_id }}\t{{ area_name(s.entity_id) or '' }}\n{% endfor %}"


def list_lights(host, token):
    """Lights with their area, for the role picker."""
    api = API(host, token)
    lights = api.lights()
    areas = {}
    try:
        for line in api.template(AREAS_TPL).splitlines():
            if "\t" in line:
                e, area = line.split("\t", 1)
                areas[e.strip()] = area.strip()
    except Exception as e:   # areas are only a nicety
        log("home assistant areas:", e)
    out = []
    for i, s in lights.items():
        a = s.get("attributes") or {}
        out.append({"id": i, "name": a.get("friendly_name") or i, "room": areas.get(i, ""),
                    "color": can_color(s), "group": bool(a.get("entity_id")), "on": s.get("state") == "on"})
    return sorted(out, key=lambda l: (l["room"] or "~", l["name"].lower()))


def list_speakers(host, token):
    """Media players, with their area and whether they can play a sound over what's on."""
    api = API(host, token)
    players = api.players()
    areas = {}
    try:
        for line in api.template(AREAS_TPL.replace("states.light", "states.media_player")).splitlines():
            if "\t" in line:
                e, area = line.split("\t", 1)
                areas[e.strip()] = area.strip()
    except Exception as e:
        log("home assistant areas:", e)
    out = []
    for i, s in players.items():
        a = s.get("attributes") or {}
        if s.get("state") == "unavailable":
            continue
        out.append({"id": i, "name": a.get("friendly_name") or i, "room": areas.get(i, ""),
                    "announce": bool(int(a.get("supported_features") or 0) & ANNOUNCE)})
    return sorted(out, key=lambda l: (l["room"] or "~", l["name"].lower()))


def identify(host, token, entity):
    """Blink a light so you can tell which one it is."""
    API(host, token).call("turn_on", {"entity_id": entity, "flash": "short"})


def check_token(host, token):
    """Raises if Home Assistant isn't there or the token is wrong."""
    r = API(host, token).get("", timeout=4)
    if not isinstance(r, dict) or "message" not in r:
        raise RuntimeError("that doesn't look like Home Assistant")


def probe(host):
    """Is Home Assistant at this address? (Its frontend serves a manifest, no login needed.)"""
    if host == SUPERVISOR:
        return {"type": "homeassistant", "host": SUPERVISOR, "name": "Home Assistant (this one)"}
    url = base_url(host)
    m = http_json(url + "/manifest.json", timeout=3)
    if "Home Assistant" not in (m.get("name") or ""):
        raise RuntimeError("not Home Assistant")
    return {"type": "homeassistant", "host": url, "name": "Home Assistant"}


def discover(timeout=2.0):
    if in_addon():   # the Home Assistant we're running inside: no token needed
        return [{"type": "homeassistant", "host": SUPERVISOR, "name": "Home Assistant (this one)"}]
    from ..discovery import mdns
    return [{"type": "homeassistant", "host": f"http://{d['ip']}:8123", "name": d["name"] or "Home Assistant"}
            for d in mdns("_home-assistant._tcp.local", timeout)]
