"""Settings (what the user chose) and state (what the app remembers between restarts).

Both live in the data directory, outside the repo: $GAMEDAYLIGHTS_DATA, else ./data.
  config.json  devices, teams, TV delay, theme ... (written by the setup wizard and the phone page)
  state.json   learned feed lag, light states saved before a game, muted game ...
Files are written owner-only because config.json holds the Hue app key.
"""
import copy
import json
import os
import sys
import threading
from pathlib import Path

from .util import log, write_json_private

DELAY_PRESETS = {   # seconds from the real play until it is on your screen
    "antenna": {"label": "Antenna (over the air)", "delay": 6},
    "cable": {"label": "Cable / satellite box", "delay": 10},
    "livetv": {"label": "Live TV app (YouTube TV, Hulu Live, Sling ...)", "delay": 35},
    "streaming": {"label": "Streaming service (Peacock, Prime, ESPN+ ...)", "delay": 45},
}

DEFAULT_CONFIG = {
    "version": 1,
    "setup_done": False,
    "devices": [],          # see drivers/__init__.py for each type's fields
    "teams": [],            # "league:ABBR", priority order (first wins when two play at once)
    "celebrate_opp": True,  # opponent scores get the same effects in their colours
    "theme_hue": False,
    "viz": "glow",
    "viz_album": True,
    "music_hue": "off",     # Hue lights with the music: "off", "team", "all" (team + flash lights that are on)      # AirPlay music: colours from the album cover      # music visualizer style: effects.VISUALIZERS     # Hue team lights take the theme's colours between games
    "flags": False,         # football: a yellow flag effect for penalties, red for coach's challenges
    "sound": {
        "on": False,        # off until you turn it on in Settings › Sounds
        "url": "",          # how speakers reach this server, e.g. http://192.168.1.20:8080 (they fetch the sounds)
        "sounds": {},       # category ("big", "small", "start", "flag", "win", "opp") -> sound; missing = default
        "team": {},         # team key -> {category: sound}: e.g. your team's own goal horn (an upload)
    },
    "pregame_minutes": 60,
    "after_win_hours": 2,
    "delay_preset": None,
    "delay": {"default": 40.0},   # per team ("nfl:CIN": 8.0) or league ("nhl": 41.0) once set, else default
    "team_settings": {},    # team key -> overrides of TEAM_DEFAULTS
    "theme": None,          # None | "shuffle" | a theme id
    "theme_brightness": {}, # theme id (or "poster" for the Plex looks) -> 0.05..1.0 on the light strings; missing = full
    # Plex: the tree in the colours of the poster of what you're watching (plex.py). users: Plex user ids or
    # names whose playback counts ("1" is the server owner); token: an X-Plex-Token (never sent to the browser)
    "plex": {"enabled": False, "url": "", "token": "", "users": ["1"], "players": [], "seerr_url": "", "seerr_key": "", "tmdb_key": ""},
    "shuffle_minutes": 5,
}

TEAM_DEFAULTS = {
    "mode": "all",      # "all": team colours all game + every score | "wins": just a win celebration at the end
    "devices": None,    # device ids that play this team's games; None = all
    "watch": None,      # delay preset for this team (e.g. antenna for one team, streaming for another)
    "win": "full",      # "full": 2-minute victory show | "short": a 10-second one
}

DEFAULT_STATE = {
    "feed_lag": {},     # league -> seconds the ESPN scoreboard trails the real play
    "snap_cal_at": {},  # league -> when the delay was last set by a snap / puck-drop tap
    "muted": None,      # game id switched off from the phone ("skip this game")
    "paused_until": None,   # pause everything (away from home): epoch seconds, or -1 until resumed
    "saved": {},        # device id -> how it was before we took it over
}


APP_MODE = False   # set by the tray app: keep data in the user's app-data folder, not ./data


def app_data_dir():
    """Per-user app data folder (desktop builds)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "GamedayLights"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "GamedayLights"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "gamedaylights"


def data_dir():
    if os.environ.get("GAMEDAYLIGHTS_DATA"):
        return Path(os.environ["GAMEDAYLIGHTS_DATA"])
    if APP_MODE or getattr(sys, "frozen", False):
        return app_data_dir()
    return Path.cwd() / "data"


class Store:
    """A JSON file with defaults, a lock and save()."""

    def __init__(self, path, defaults):
        self.path, self.lock = Path(path), threading.RLock()
        self.data = copy.deepcopy(defaults)
        try:
            with open(self.path) as f:
                self.data.update(json.load(f))
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"could not read {self.path} ({e}); starting from defaults")

    def __getitem__(self, k):
        return self.data[k]

    def get(self, k, default=None):
        return self.data.get(k, default)

    def __setitem__(self, k, v):
        with self.lock:
            self.data[k] = v

    def update(self, **kw):
        with self.lock:
            self.data.update(kw)
            self.save()

    def save(self):
        with self.lock:
            try:
                write_json_private(self.path, self.data)
            except Exception as e:
                log(f"could not save {self.path}: {e}")


class Config(Store):
    def __init__(self, path=None):
        super().__init__(path or data_dir() / "config.json", DEFAULT_CONFIG)

    def delay(self, key):
        """TV delay for a team key ("nfl:CIN") or league id: the team's own, else its league's, else default."""
        d = self.data["delay"]
        for k in (key, key.split(":", 1)[0]):
            if k in d:
                return float(d[k])
        return float(d.get("default", 40.0))

    def set_delay(self, key, seconds):
        with self.lock:
            self.data["delay"][key] = round(max(0.0, min(180.0, float(seconds))), 1)
            self.save()

    def apply_preset(self, preset):
        p = DELAY_PRESETS[preset]
        with self.lock:   # a new default resets calibrations, except teams watched a different way
            keep = {k: v for k, v in self.data["delay"].items() if self.team(k)["watch"]}
            self.data["delay"] = dict(keep, default=float(p["delay"]))
            self.data["delay_preset"] = preset
            self.save()

    def team(self, key):
        s = dict(TEAM_DEFAULTS)
        s.update(self.data.get("team_settings", {}).get(key, {}))
        return s

    def set_team(self, key, **kw):
        """Change a team's settings (validated). Setting `watch` also sets that team's delay."""
        with self.lock:
            ts = self.data.setdefault("team_settings", {}).setdefault(key, {})
            if kw.get("mode") in ("all", "wins"):
                ts["mode"] = kw["mode"]
            if kw.get("win") in ("full", "short"):
                ts["win"] = kw["win"]
            if "devices" in kw:
                ts["devices"] = [str(x) for x in kw["devices"]] if kw["devices"] else None
            if "watch" in kw:
                w = kw["watch"] if kw["watch"] in DELAY_PRESETS else None
                ts["watch"] = w
                if w:
                    self.data["delay"][key] = float(DELAY_PRESETS[w]["delay"])
                else:
                    self.data["delay"].pop(key, None)
            self.save()
            return self.team(key)

    def device(self, dev_id):
        return next((d for d in self.data["devices"] if d["id"] == dev_id), None)

    def public(self):
        """Config for the browser: everything except secrets."""
        out = copy.deepcopy(self.data)
        for d in out["devices"]:
            if "key" in d:
                d["paired"] = bool(d.pop("key"))
            d.pop("clientkey", None)
        px = out.get("plex") or {}
        px["token_set"] = bool(px.pop("token", ""))
        px["seerr_key_set"] = bool(px.pop("seerr_key", ""))
        px["tmdb_key_set"] = bool(px.pop("tmdb_key", ""))
        out["plex"] = px
        return out


class State(Store):
    def __init__(self, path=None):
        super().__init__(path or data_dir() / "state.json", DEFAULT_STATE)

    def feed_lag(self, league):
        return float(self.data["feed_lag"].get(league, 8.0))
