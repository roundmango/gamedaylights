"""Web UI + JSON API (stdlib http.server). Meant for your home network only: there is no login."""
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, colors, discovery, plex, sounds
from .config import DELAY_PRESETS
from .drivers import PAIRERS, TYPES
from .drivers import homeassistant as ha_drv
from .drivers import hue as hue_drv
from .effects import THEMES, VISUALIZERS
from .engine import local_ip
from .leagues import LEAGUES
from .util import log

WEB = Path(__file__).parent / "web"
STATIC = {"/": "index.html", "/setup": "setup.html", "/app.css": "app.css", "/common.js": "common.js",
          "/index.js": "index.js", "/setup.js": "setup.js", "/favicon.svg": "favicon.svg",
          "/apple-touch-icon.png": "apple-touch-icon.png", "/icon-192.png": "icon-192.png", "/icon-512.png": "icon-512.png",
          "/manifest.webmanifest": "manifest.webmanifest"}
SOUND_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
               ".ogg": "audio/ogg", ".flac": "audio/flac"}
CTYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".png": "image/png",
          ".webmanifest": "application/manifest+json"}


class App:
    """What the request handler needs: config, state, engine, plus background jobs (pairing, scans)."""

    def __init__(self, cfg, state, engine):
        self.cfg, self.state, self.engine = cfg, state, engine
        self.plex = plex.Plex(cfg, engine)   # (its poller is started by `serve`, not here)
        threading.Thread(target=self._sounds, daemon=True).start()
        self.pairing = {}   # device id -> {"state": "waiting"|"paired"|"error"|"timeout", "msg", "until"}
        self.scan = {"running": False, "found": [], "at": 0}

    # ---- devices ----
    @staticmethod
    def _sounds():
        try:
            sounds.ensure()
        except Exception as e:
            log("sounds: couldn't write the built-in sounds:", e)

    def add_device(self, body):
        t, host = body.get("type"), (body.get("host") or "").strip()
        if t not in TYPES:
            raise ValueError("unknown device type")
        if t != "preview" and not host:
            raise ValueError("host needed")
        for d in self.cfg["devices"]:
            if d["type"] == t and d.get("host") == host and t != "preview":
                return d
        d = {"id": uuid.uuid4().hex[:8], "type": t, "name": body.get("name") or "", "enabled": True}
        if host:
            d["host"] = host
        if t in ("hue", "homeassistant"):
            d["lights"] = {}
        if t == "homeassistant" and host == ha_drv.SUPERVISOR:
            d["key"] = "supervisor"   # the add-on's own token is used (it lives in the environment, not here)
        if t == "preview":
            d["leds"] = int(body.get("leds") or 200)
            d["layout"] = {"turns": 7}
            d["name"] = d["name"] or "Preview (in this page)"
        if t == "wled":
            d["layout"] = {"turns": 1, "reverse": False}
        if t == "govee":
            d["role"] = "team"
        with self.cfg.lock:
            self.cfg["devices"].append(d)
            self.cfg.save()
        self.engine.reload = True
        return d

    def update_device(self, body):
        d = self.cfg.device(body.get("id"))
        if not d:
            raise ValueError("no such device")
        with self.cfg.lock:
            for k in ("name", "enabled", "brightness", "layout", "lights", "udp_port", "leds", "role", "volume", "speakers", "when"):
                if k in body:
                    d[k] = body[k]
            self.cfg.save()
        self.engine.reload = True
        return d

    def remove_device(self, dev_id):
        with self.cfg.lock:
            self.cfg["devices"] = [d for d in self.cfg["devices"] if d["id"] != dev_id]
            self.cfg.save()
        self.engine.reload = True

    PAIR_HELP = {"hue": "Press the round button on top of the bridge now...",
                 "nanoleaf": "Hold the power button on the controller for 5-7 seconds, until the lights flash...",
                 "syncbox": "Hold the button on the front of the Sync Box for 3 seconds, until it blinks green..."}

    def start_pair(self, dev_id):
        """Hue bridge or Nanoleaf: keep asking for a key for 60 s while the user presses the button."""
        d = self.cfg.device(dev_id)
        if not d or d["type"] not in PAIRERS:
            raise ValueError("this device doesn't need pairing")
        job = {"state": "waiting", "msg": self.PAIR_HELP[d["type"]], "until": time.time() + 60}
        self.pairing[dev_id] = job

        def run():
            while time.time() < job["until"]:
                try:
                    key = PAIRERS[d["type"]](d["host"])
                except Exception as e:
                    job.update(state="error", msg=f"Couldn't reach it: {e}")
                    return
                if key:
                    with self.cfg.lock:
                        d["key"] = key
                        self.cfg.save()
                    self.engine.reload = True
                    job.update(state="paired", msg="Paired!")
                    log(f"{d['type']} {d['host']}: paired")
                    return
                time.sleep(2)
            job.update(state="timeout", msg="The button wasn't pressed in time. Try again.")
        threading.Thread(target=run, daemon=True).start()
        return job

    def run_scan(self):
        if self.scan["running"]:
            return
        self.scan["running"] = True

        def run():
            try:
                self.scan["found"] = discovery.all_devices()
            except Exception as e:
                log("scan error:", e)
            finally:
                self.scan.update(running=False, at=time.time())
        threading.Thread(target=run, daemon=True).start()

    # ---- status for the phone page ----
    def status(self):
        e, cfg = self.engine, self.cfg
        g = e.status["game"]
        t = time.time()
        lid = g["league"] if g else (cfg["teams"][0].split(":", 1)[0] if cfg["teams"] else "nfl")
        lg = LEAGUES.get(lid, LEAGUES["nfl"])
        at = e.status["last_score_at"]
        # the delay shown/changed on the game page: the playing team's, else your first team's
        dkey = g["team"] if g else (cfg["teams"][0] if cfg["teams"] else "default")
        return {
            "version": __version__, "setup_done": cfg["setup_done"],
            "game": g, "league": lid, "delay": cfg.delay(dkey), "delay_key": dkey,
            "delay_team": (g["abbr"] if g else dkey.split(":", 1)[-1] if dkey != "default" else ""), "feed_lag": self.state.feed_lag(lid),
            "last_score": e.status["last_score"], "ago": int(t - at) if at else None,
            "hist": [[round(t - a, 1), c, p] for a, c, p in e.status["hist"]],
            "muted": bool(self.state["muted"]), "skipped": self.state["muted"],
            "paused_until": self.state["paused_until"] if e.paused() else None,
            "next_game": {k: (e.status.get("next_game") or {}).get(k) for k in ("id", "abbr", "opp_abbr", "start")}
                         if e.status.get("next_game") else None, "cal": e.status["cal_msg"], "pending_taps": len(e.status["taps"]),
            "tap_label": lg.tap_label, "tap_help": lg.tap_help, "period_label": lg.period_label,
            "periods": lg.periods, "has_clock": lg.has_clock, "clock_up": lg.clock_up,
            "theme": cfg["theme"], "theme_now": e.status["theme_now"], "themes": THEMES,
            "theme_cur": ("poster" if e.theme.get("cur") in ("poster", "intermission") else e.theme.get("cur")) if e.theme.get("on") else None,
            "theme_brightness": cfg.get("theme_brightness") or {},
            "playing": e.status["playing"],
            "devices": [d.status() for d in e.devices],
            "has_pixels": any(d.kind == "pixels" for d in e.devices),
            "has_hue": any(d.type == "hue" for d in e.devices), "theme_hue": cfg["theme_hue"],
            "dancing": time.time() - e.mic["at"] < 1.5, "airplay": bool(os.environ.get("AIRPLAY_PIPE")) and os.path.exists(os.environ["AIRPLAY_PIPE"]),
            "timing": {k: g.get("report") for k, g in e.gaps.items()}, "viz": cfg["viz"], "viz_album": cfg["viz_album"], "music_hue": cfg["music_hue"], "now_playing": e.now_playing_status(), "visualizers": {k: v[0] for k, v in VISUALIZERS.items()},
            "plex": self.plex_status(),
            "teams": cfg["teams"], "test_buttons": {l.id: l.test_buttons for l in LEAGUES.values()},
            "league_names": {l.id: l.name for l in LEAGUES.values()},
        }

    def plex_status(self):
        s = self.plex.settings()
        return dict(self.plex.status, enabled=bool(s["enabled"]), url=s["url"], token_set=bool(s["token"]),
                    users=s["users"], players=s["players"], waiting=bool(self.engine.poster and self.engine.status["game"]),
                    seerr_url=s.get("seerr_url", ""), seerr_key_set=bool(s.get("seerr_key")), tmdb_key_set=bool(s.get("tmdb_key")),
                    now_playing_app=(self.plex.ext or {}).get("app"))

    def plex_settings(self, b):
        """enabled, url, token (set it; "" leaves it, clear_token removes it), users (list or "1, name")."""
        with self.cfg.lock:
            s = self.plex.settings()
            if "enabled" in b:
                s["enabled"] = bool(b["enabled"])
            if "url" in b:
                u = str(b["url"] or "").strip().rstrip("/")
                if u and "://" not in u:
                    u = "http://" + u
                s["url"] = u
            if b.get("token"):
                s["token"] = str(b["token"]).strip()
            if b.get("clear_token"):
                s["token"] = ""
            if "users" in b:
                us = b["users"] if isinstance(b["users"], list) else str(b["users"] or "").split(",")
                s["users"] = [str(x).strip() for x in us if str(x).strip()] or ["1"]
            if "seerr_url" in b:
                u = str(b["seerr_url"] or "").strip().rstrip("/")
                s["seerr_url"] = ("http://" + u) if u and "://" not in u else u
            for k in ("seerr_key", "tmdb_key"):   # like the token: "" leaves it, clear_<k> removes it
                if b.get(k):
                    s[k] = str(b[k]).strip()
                if b.get("clear_" + k):
                    s[k] = ""
            if "players" in b:   # [] = any player
                ps = b["players"] if isinstance(b["players"], list) else str(b["players"] or "").split(",")
                s["players"] = list(dict.fromkeys(str(x).strip() for x in ps if str(x).strip()))
            self.cfg["plex"] = s
            self.cfg.save()
        self.plex.last_mine = 0
        threading.Thread(target=self.plex.tick, daemon=True).start()   # check now, not in up to 10 s
        return self.plex_status()

    def teams(self, league):
        lg = LEAGUES[league]
        mine = self.cfg["teams"]
        return [dict(t, on=t["key"] in mine, rank=(mine.index(t["key"]) if t["key"] in mine else None),
                     base=colors.rgbw_to_css(colors.palette(t["key"])["base"]),
                     accent=colors.rgbw_to_css(colors.palette(t["key"])["accent"]))
                for t in lg.teams()]


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "gamedaylights"

        def log_message(self, *a):
            pass

        def reply(self, body, code=200, ctype="application/json"):
            b = body if isinstance(body, bytes) else (body.encode() if isinstance(body, str) else json.dumps(body).encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def redirect(self, to):
            self.send_response(302)
            self.send_header("Location", to)
            self.end_headers()

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            p = u.path
            try:
                if p == "/" and not app.cfg["setup_done"]:
                    return self.redirect("setup")   # relative: works behind a path prefix (Home Assistant ingress)
                if p in STATIC:
                    f = WEB / STATIC[p]
                    return self.reply(f.read_bytes(), ctype=CTYPES[f.suffix])
                if p == "/api/status":
                    return self.reply(app.status())
                if p == "/api/airplay/art":   # the AirPlay track's album cover
                    art = app.engine.album.get("art")
                    if not art:
                        return self.reply({"error": "no cover"}, 404)
                    return self.reply(art, ctype="image/png" if art[:4] == b"\x89PNG" else "image/jpeg")
                if p.startswith("/sounds/"):   # for speakers to fetch
                    f = sounds.path_for(p[8:] if p.startswith("/sounds/custom/") else p[8:].removesuffix(".wav"))
                    if not f:
                        log(f"sound: {self.client_address[0]} asked for {p}, which isn't there")
                        return self.reply({"error": "not found"}, 404)
                    app.engine.fetched[self.client_address[0]] = time.time()
                    return self.reply(f.read_bytes(), ctype=SOUND_TYPES.get(f.suffix.lower(), "application/octet-stream"))
                if p == "/api/sounds":
                    return self.reply({"builtin": sounds.BUILTIN, "custom": sounds.customs(),
                                       "categories": {k: {"label": l, "default": d} for k, (l, d) in sounds.CATEGORIES.items()},
                                       "speakers": [d.status() for d in app.engine.speakers],
                                       "auto_url": auto_sound_base(app.engine)})
                if p == "/api/config":
                    return self.reply(dict(app.cfg.public(), presets=DELAY_PRESETS,
                                           leagues=[{"id": l.id, "name": l.name, "sport": l.sport} for l in LEAGUES.values()]))
                if p == "/api/teams":
                    return self.reply({"teams": app.teams(q.get("league", "nfl"))})
                if p == "/api/preview":
                    return self.reply({"devices": [{"id": d.id, "name": d.name, "colors": d.last,
                                                    "y": [round(v, 3) for v in d.y], "a": [round(v, 3) for v in d.a]}
                                                   for d in app.engine.pixels if d.type == "preview" and d.ok]})
                if p == "/api/scan":
                    return self.reply({"running": app.scan["running"], "found": app.scan["found"], "at": app.scan["at"]})
                if p in ("/api/pair", "/api/hue/pair"):
                    return self.reply(app.pairing.get(q.get("id"), {"state": "idle"}))
                if p == "/api/speakers":   # Home Assistant media players, for the sound picker
                    d = app.cfg.device(q.get("id"))
                    if not d or d["type"] != "homeassistant" or not d.get("key"):
                        return self.reply({"error": "not connected"}, 400)
                    picked = set(d.get("speakers") or [])
                    return self.reply({"speakers": [dict(s, on=s["id"] in picked)
                                                    for s in ha_drv.list_speakers(d["host"], d["key"])]})
                if p in ("/api/hue/lights", "/api/lights"):   # Hue bridge or Home Assistant: lights to pick roles for
                    d = app.cfg.device(q.get("id"))
                    if not d or not d.get("key"):
                        return self.reply({"error": "not paired"}, 400)
                    roles = d.get("lights") or {}
                    drv = ha_drv if d["type"] == "homeassistant" else hue_drv
                    return self.reply({"lights": [dict(l, role=roles.get(l["id"], "none"))
                                                  for l in drv.list_lights(d["host"], d["key"])]})
                return self.reply({"error": "not found"}, 404)
            except Exception as e:
                log("web error:", self.path, type(e).__name__, e)
                return self.reply({"error": str(e)}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            p = u.path
            if p == "/api/sound/upload":   # raw file body, ?name=goal.mp3
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if not 0 < n <= 15_000_000:
                        raise ValueError("pick a sound file under 15 MB")
                    name = sounds.safe_name(parse_qs(u.query).get("name", [""])[0])
                    (sounds.folder() / "custom" / name).write_bytes(self.rfile.read(n))
                    log("sound uploaded:", name)
                    return self.reply({"ok": True, "ref": "custom/" + name})
                except ValueError as e:
                    return self.reply({"error": str(e)}, 400)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            except Exception:
                return self.reply({"error": "bad JSON"}, 400)
            try:
                return self.reply(self.post(p, body) or {"ok": True})
            except ValueError as e:
                return self.reply({"error": str(e)}, 400)
            except Exception as e:
                log("web error:", p, type(e).__name__, e)
                return self.reply({"error": str(e)}, 500)

        def post(self, p, b):
            e, cfg = app.engine, app.cfg
            if p == "/api/scan":
                app.run_scan()
            elif p == "/api/probe":
                found = discovery.probe_host(b.get("host", "").strip())
                if not found:
                    raise ValueError("No Twinkly, WLED, Hue bridge, Nanoleaf, Govee light or Home Assistant answered at that address.")
                return {"device": found}
            elif p == "/api/devices/add":
                return {"device": app.add_device(b)}
            elif p == "/api/devices/update":
                return {"device": app.update_device(b)}
            elif p == "/api/devices/remove":
                app.remove_device(b.get("id"))
            elif p == "/api/devices/test":
                e.request("test:" + str(b.get("id")))
            elif p in ("/api/pair", "/api/hue/pair"):
                return app.start_pair(b.get("id"))
            elif p in ("/api/hue/identify", "/api/identify"):
                d = cfg.device(b.get("id"))
                (ha_drv if d["type"] == "homeassistant" else hue_drv).identify(d["host"], d["key"], b.get("light"))
            elif p == "/api/devices/token":   # Home Assistant outside the add-on: a long-lived access token
                d = cfg.device(b.get("id"))
                tok = (b.get("token") or "").strip()
                if not d or d["type"] != "homeassistant":
                    raise ValueError("no such Home Assistant")
                try:
                    ha_drv.check_token(d["host"], tok)
                except Exception as ex:
                    raise ValueError(f"Home Assistant didn't accept that token ({ex})")
                with cfg.lock:
                    d["key"] = tok
                    cfg.save()
                e.reload = True
            elif p == "/api/mic":   # the game page's "Dance to music": what the phone's mic hears
                e.heard(b.get("loud", 0), int(b.get("beat", 0)), b.get("bands") or [])
            elif p == "/api/teams":
                teams = [t for t in b.get("teams", []) if isinstance(t, str) and t.split(":", 1)[0] in LEAGUES]
                cfg.update(teams=list(dict.fromkeys(teams)))
                log("teams now:", ", ".join(cfg["teams"]) or "none")
            elif p == "/api/settings":
                for k in ("celebrate_opp", "flags", "theme_hue", "viz", "viz_album", "music_hue", "pregame_minutes", "after_win_hours", "setup_done", "shuffle_minutes"):
                    if k in b:
                        cfg[k] = b[k]
                cfg.save()
                if b.get("delay_preset") in DELAY_PRESETS:
                    cfg.apply_preset(b["delay_preset"])
            elif p == "/api/plex":   # settings; the reply has the status, never the token
                return app.plex_settings(b)
            elif p == "/api/nowplaying":   # Home Assistant: what an Apple TV is playing (app, title, state ...)
                return app.plex.now_playing(b)
            elif p == "/api/plex/preview":   # {"rating_key": "123"}: a library item's colours, lights untouched
                return app.plex.preview(b.get("rating_key"))
            elif p == "/api/delay":
                cfg.set_delay(b.get("key") or b.get("league") or "default", b["v"])
            elif p == "/api/team":   # per-team settings: mode, devices, watch, win
                key = b.get("key")
                if key not in cfg["teams"]:
                    raise ValueError("not one of your teams")
                fields = {k: b[k] for k in ("mode", "devices", "watch", "win") if k in b}
                return {"team": cfg.set_team(key, **fields)}
            elif p == "/api/tap":
                return {"msg": e.tap()}
            elif p == "/api/saw":
                return {"msg": e.saw_score()}
            elif p == "/api/theme_brightness":   # {theme, v}: one look's brightness, 0.05..1 (it applies from the next frame)
                k, v = str(b.get("theme") or ""), b.get("v")
                if not (k in THEMES or k == "poster"):
                    return {"msg": "Unknown theme"}
                with cfg.lock:
                    tb = dict(cfg.get("theme_brightness") or {})
                    tb[k] = round(max(0.05, min(1.0, float(v))), 2)
                    cfg.update(theme_brightness=tb)
                return {"theme_brightness": tb}
            elif p == "/api/theme":
                v = b.get("v")
                cfg.update(theme=v if (v in THEMES or v == "shuffle") else None)
                if e.status["game"] and v in THEMES:   # game lights are on: show it once as a preview
                    e.request(v)
                    return {"msg": f"Previewing {THEMES[v]} now. It takes over when the game's over."}
                e.request("stop")   # cut short whatever's showing so the change is instant
                if cfg["theme"] and e.status["game"]:
                    return {"msg": "Saved. It starts when the game's over."}
            elif p == "/api/sound":   # settings: on, url, sounds {category: ref}, team {key: {category: ref}}
                with cfg.lock:
                    sc = cfg["sound"]
                    if "on" in b:
                        sc["on"] = bool(b["on"])
                    if "url" in b:
                        sc["url"] = str(b["url"]).strip().rstrip("/")
                    for k in ("sounds", "team"):
                        if isinstance(b.get(k), dict):
                            sc[k] = b[k]
                    cfg["sound"] = sc
                    cfg.save()
            elif p == "/api/sound/test":
                if not e.speakers:
                    raise ValueError("Add a speaker first.")
                d = next((d for d in e.speakers if d.id == b.get("speaker") and d.type == "sonos"), None)
                if d:
                    return sonos_test(e, d, b.get("ref") or "horn")
                if not e.play_sound(b.get("ref"), b.get("speaker")):
                    raise ValueError("That sound isn't there any more.")
                msg = "Sent to your speakers." + ("" if cfg["sound"].get("on") else " (Sounds are off for games: tick Play sounds.)")
                return {"msg": msg}
            elif p == "/api/sound/delete":
                f = sounds.path_for("custom/" + sounds.safe_name(b.get("name", "")))
                if f:
                    f.unlink()
            elif p == "/api/play":
                if b.get("league") in LEAGUES:
                    e.request(f"play:{b['league']}:{b.get('kind')}")
            elif p in ("/api/mute", "/api/unmute", "/api/stop", "/api/demo", "/api/skip", "/api/resume"):
                e.request(p[5:])
            elif p == "/api/pause":   # {"hours": 24} or {"hours": null} = until resumed
                h = b.get("hours")
                e.request("pause:" + ("-1" if h in (None, "", -1) else str(float(h) * 3600)))
            else:
                raise ValueError("unknown action")

    return Handler


def auto_sound_base(e):
    """The address speakers would use if none is set (shown on the setup page as the default)."""
    son = next((d for d in e.speakers if d.type == "sonos"), None)
    return f"http://{local_ip(son.host if son else None)}:{os.environ.get('PORT') or 8080}"


def sonos_test(e, d, ref):
    """Play a sound on one Sonos and wait for it to fetch the file, so the page can say what's wrong."""
    url = e.sound_url(ref, d)
    t0 = time.time()
    try:
        d.send(url)
    except Exception as ex:
        d.ok, d.error = False, str(ex)
        log(f"sonos {d.host}: test: {ex}")
        raise ValueError(f"{d.name}: {ex}") from None
    d.ok, d.error = True, None
    while time.time() < t0 + 6:
        if e.fetched.get(d.host, 0) >= t0:
            log(f"sonos {d.name}: test sound fetched from {url}")
            on = e.cfg["sound"].get("on")
            return {"msg": f"Playing on {d.name}." + ("" if on else " Sounds are off for games: tick Play sounds on the More tab.")}
        time.sleep(0.2)
    base = e.sound_base(d)
    log(f"sonos {d.name}: took the test sound but never fetched {url}")
    raise ValueError(f"{d.name} didn't fetch the sound from {base}. That has to be this machine's address on your "
                     f"network, reachable from the speaker (check a firewall). Fix it under Sounds on the More tab, "
                     f"or leave it blank to work it out.")


def serve(app, port, host="0.0.0.0"):
    """Bind now (so a busy port fails at startup) and serve in a background thread."""
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"web page on http://{host if host != '0.0.0.0' else 'localhost'}:{port}")
    return srv
