"""The game loop: watch the scoreboard, time effects to the TV, drive the lights.

Timing (ported unchanged from the original script, where it was "right on the mark"):
  * A score seen on the scoreboard at `now` happened about feed_lag seconds earlier, and the TV shows it
    `delay` seconds after it happened:  show at  now - feed_lag + delay.
  * When ESPN posts the scoring play (1-2 min later) with its wallclock, the time is refined to
    wallclock + after_play + delay, and feed_lag is learned from it (only 0-20 s: longer means a replay
    review held the score, not normal lag).
  * Delay calibration: the user taps when they see a snap / puck drop; once the play-by-play has that
    play, delay = tap - play wallclock (picking the play closest to the current delay).
  * "I saw the score" button: if the delay was tap-calibrated recently, it corrects feed_lag instead.
"""
import base64
import collections
import json
import os
import random
import socket
import statistics
import threading
import time

from . import colors, drivers, sounds
from .effects import BAND_COLOURS, THEME_HUE, THEME_LENGTH, THEMES, Bars, Show, visualizer
from .config import data_dir
from .leagues import LEAGUES, league_of
from .util import log

FPS = 20
FADE = 1.5   # seconds to blend from an effect (or one theme) into whatever is shown next
POSTER_FADE = 6   # Plex: slower cross-fades into, between and out of poster looks
PAUSE_FADE = 3    # Plex: between the drift and the intermission (paused) look
POSTER_LOOKS = ("poster", "intermission")
POLL_LIVE, POLL_IDLE = 3, 10   # scoreboard poll interval (s) during play / otherwise
AMBIENT = set(THEMES) | set(POSTER_LOOKS)   # looks shown between games (the music visualizer can dance over these)


class Engine:
    def __init__(self, cfg, state):
        self.cfg, self.state = cfg, state
        self.requests = collections.deque()
        self.lock = threading.RLock()
        self.tap_hist = {}   # team -> recent calibration taps (see _tap_delay)
        self.status = {"game": None, "last_score_at": None, "last_score": "", "hist": [], "taps": [],
                       "cal_msg": "", "theme_now": None, "playing": None}
        self.devices, self.pixels, self.scenes, self.shows = [], [], [], {}
        self.fetched = {}   # speaker IP -> when it last fetched a sound from us (for the setup page's test)
        self.reload = True
        self.theme = {"on": False, "cur": None, "since": 0, "t0": 0}
        self.next_start_retry = 0
        self.last_keepalive = 0
        self.last_frame = {}   # device id -> the frame it shows now
        self.fade = None       # {"t0", "from": {device id: frame}}: blending out of what was showing
        # music heard by a phone's mic (the game page's "Dance to music"): loudness, last beat, last heard
        self.mic = {"loud": 0.0, "beat": 0, "beat_at": 0.0, "at": 0.0, "bands": []}
        self.bars, self.bars_at = Bars(), 0.0
        self.viz_state = {}
        self.gaps = {}
        self.album = {}   # AirPlay: title, artist, album, art (image bytes), colours, at
        try:   # the last song's cover, from before a restart
            j = json.loads((data_dir() / "airplay-cover.json").read_text())
            self.album.update(art=base64.b64decode(j["art"]), colours=[tuple(c) for c in j["colours"] or []] or None)
        except (OSError, ValueError, KeyError):
            pass   # device id -> a visualizer's own state (rings, sparkles...)
        self.mic_k = 0.0   # how far the tree is dancing: 0..1, eased in and out
        # Plex (plex.py): the look made from the poster of what you're watching, None when you aren't.
        # Shown instead of the theme between games; a game's lights win over it, AirPlay music dances over it.
        self.poster = None

    def set_poster(self, look):
        self.poster = look

    # ---------- devices ----------
    def load_devices(self):
        for d in self.devices:
            if d.active:
                self.safe(d.release)
        self.devices = drivers.build(self.cfg, self.state)
        for d in self.devices:
            d.start()
        self.pixels = [d for d in self.devices if d.kind == "pixels"]
        self.scenes = [d for d in self.devices if d.kind == "scene"]
        self.speakers = [d for d in self.devices if d.plays_sound]
        self.shows = {d.id: Show(d) for d in self.pixels if d.ok}
        self.reload = False
        self.next_start_retry = time.time() + 60

    def retry_failed(self):
        if time.time() < self.next_start_retry:
            return
        self.next_start_retry = time.time() + 60
        self.busy(self._retry)

    def _retry(self):
        for d in self.devices:
            if not d.ok:
                d.start()
                if d.ok and d.kind == "pixels":
                    self.shows[d.id] = Show(d)

    def busy(self, fn, *a):
        """Run a slow call (the network: ESPN, a light that's offline) while the theme keeps drawing, so the
        tree's realtime stream doesn't freeze for it. Without a theme on it's just a call."""
        if not (self.theme["on"] and self.theme["cur"]):
            return fn(*a)
        box = {}

        def run():
            try:
                box["r"] = fn(*a)
            except Exception as e:
                box["e"] = e
        t = threading.Thread(target=run, daemon=True)
        t.start()
        while t.is_alive():
            if not self.frames(self.theme["cur"], THEME_LENGTH, self.theme["t0"], time.time() + 0.05):
                break   # a phone request is waiting: stop drawing, just wait
        t.join()
        if "e" in box:
            raise box["e"]
        return box.get("r")

    @staticmethod
    def safe(fn, *a):
        try:
            return fn(*a)
        except Exception as e:
            log(f"device error ({getattr(fn, '__qualname__', fn)}): {type(e).__name__}: {e}")

    def take_over(self, pixels=True, scenes=True, ids=None):
        """ids: only these device ids (the lights picked for a team); None = all."""
        for d in (self.pixels if pixels else []) + (self.scenes if scenes else []):
            if d.ok and not d.active and (ids is None or d.id in ids):
                self.safe(d.take_over)

    def release(self, pixels=True, scenes=True):
        for d in (self.pixels if pixels else []) + (self.scenes if scenes else []):
            if d.active or d.saved:
                self.safe(d.release)
        if pixels:
            self.theme["on"] = False
            self.status["theme_now"] = None

    def keepalive(self, force=False):
        if force or time.time() - self.last_keepalive > 30:
            self.last_keepalive = time.time()
            for d in self.pixels:
                if d.ok and d.active:
                    self.safe(d.keepalive)

    def use(self, pal):
        for s in self.shows.values():
            s.use(pal)

    def fade_out(self, secs=FADE, frm=None):
        """The next frames blend in from what's showing now (or frm), over secs (no jump after an effect)."""
        self.fade = {"t0": time.time(), "from": dict(self.last_frame) if frm is None else frm, "len": secs}

    def fade_to_black(self, secs):
        """Dim whatever is showing down to off, smoothly (before handing the lights back)."""
        t0, frm = time.time(), dict(self.last_frame)
        while time.time() - t0 < secs and not self.requests:
            tick = time.time()
            k = (tick - t0) / secs
            k = 1 - k * k * (3 - 2 * k)
            for d in self.pixels:
                if d.ok and d.active and d.id in frm:
                    self.safe(d.frame, [tuple(x * k for x in c) for c in frm[d.id]])
            time.sleep(max(0.0, 1 / FPS - (time.time() - tick)))

    def now_playing(self, track, art=None, colours=None):
        """AirPlay track info (and its cover, with the colours picked from it)."""
        a = self.album   # (the cover can come before or after the title: each replaces only its own part)
        if art is not None:
            a.update(art=art or None, colours=colours)
            log(f"airplay: cover, colours {colours}" if art else "airplay: no cover")
            try:   # kept, so a restart mid-song doesn't lose it (AirPlay sends the cover once, as the song starts)
                f = data_dir() / "airplay-cover.json"
                if art:
                    f.write_text(json.dumps({"art": base64.b64encode(art).decode(), "colours": colours}))
                else:
                    f.unlink(missing_ok=True)
            except OSError as e:
                log("airplay: couldn't keep the cover:", e)
        if track.get("title") and track.get("title") != a.get("title"):
            log(f"airplay: {track.get('title')} - {track.get('artist')}")
        if track.get("title"):
            a.update(title=track["title"], artist=track.get("artist"), album=track.get("album"))
        a["at"] = time.time()

    def now_playing_status(self):
        a = self.album
        if not a.get("title") or time.time() - self.mic["at"] > 5:
            return None
        return {"title": a["title"], "artist": a.get("artist"), "album": a.get("album"), "art": bool(a.get("art")),
                "colours": ["#%02x%02x%02x" % tuple(c[:3]) for c in a.get("colours") or []]}

    def album_cols(self):
        """The album cover's colours while its music plays (and the setting is on), else None."""
        if self.cfg["viz_album"] and self.album.get("colours") and time.time() - self.mic["at"] < 1.5:
            return self.album["colours"]
        return None

    def _gap(self, what, now):
        """Timing health (for /api/status): the longest gap between calls over the last few seconds."""
        g = self.gaps.setdefault(what, {"last": now, "max": 0.0, "since": now, "n": 0, "rate": 0.0})
        g["max"], g["last"], g["n"] = max(g["max"], now - g["last"]), now, g["n"] + 1
        if now - g["since"] > 5:
            g["report"] = {"max_gap_ms": int(g["max"] * 1000), "per_s": round(g["n"] / (now - g["since"]), 1)}
            g.update(max=0.0, since=now, n=0)

    def heard(self, loud, beat, bands=()):
        """A phone's mic report (about 20 a second): loudness 0..1, its beat counter, band levels 0..1."""
        m, now = self.mic, time.time()
        self._gap("music", now)
        m["bands"] = [max(0.0, min(1.0, float(v))) for v in list(bands)[:16]]
        if beat != m["beat"]:
            m["beat"], m["beat_at"] = beat, now
        m["loud"], m["at"] = max(0.0, min(1.0, float(loud))), now

    def draw(self, fn, s, length=0):
        now = time.time()
        self._gap("draw", now)
        live = fn in AMBIENT and now - self.mic["at"] < 1.5   # the phone stopped (or locked): fade out
        self.mic_k = max(0.0, min(1.0, self.mic_k + (1 if live else -1) / (FPS * 1.5)))
        if self.mic_k > 0:
            dt, self.bars_at = min(0.2, now - self.bars_at), now
            self.bars.step(self.mic["bands"] if live else [], dt)
        fade = self.fade if self.fade and now - self.fade["t0"] < self.fade.get("len", FADE) else None
        if fade:
            k = (now - fade["t0"]) / fade.get("len", FADE)
            k = k * k * (3 - 2 * k)   # ease in and out
        for d in self.pixels:
            show = self.shows.get(d.id)
            if not (d.ok and d.active and show):
                continue
            try:
                f = getattr(show, fn)(s, length) if fn != "team" else show.team(s)
                if self.mic_k > 0 and fn in AMBIENT:   # the visualizer, blended in over the theme as it starts / stops
                    st = self.viz_state.setdefault(d.id, {})
                    v = visualizer(show.t, self.bars, now - self.mic["beat_at"], self.cfg["viz"], now, st, f,
                                   self.album_cols())
                    k2 = self.mic_k
                    f = [tuple(x + (y - x) * k2 for x, y in zip((tuple(o) + (0,))[:4], n)) for o, n in zip(f, v)]
                dim = self.look_brightness(fn)
                if dim < 1:   # this theme's brightness slider (the phone page)
                    f = [tuple(v * dim for v in c) for c in f]
                old = fade["from"].get(d.id) if fade else None
                if old and len(old) == len(f):
                    f = [tuple(a + (b - a) * k for a, b in zip(o, n)) for o, n in zip(old, f)]
                self.last_frame[d.id] = f
                d.frame(f)
            except Exception as e:
                log(f"{d.name}: {type(e).__name__}: {e}")
                d.ok, d.error = False, str(e)

    def look_brightness(self, fn):
        """A between-games look's own brightness (1.0 = as designed). The Plex looks share one setting."""
        if fn not in AMBIENT:
            return 1.0
        key = "poster" if fn in POSTER_LOOKS else fn
        try:
            return max(0.05, min(1.0, float((self.cfg.get("theme_brightness") or {}).get(key, 1.0))))
        except (TypeError, ValueError):
            return 1.0

    def frames(self, fn, length, t0, until):
        """Draw fn from t0 until `until` or a phone request. Returns False if interrupted."""
        while time.time() < until:
            if self.requests:
                return False
            tick = time.time()
            self.draw(fn, tick - t0, length)
            time.sleep(max(0.0, 1 / FPS - (time.time() - tick)))
        return True

    # ---------- effects ----------
    def play(self, league, kind, pal, home):
        """Run one event effect on every device, in `pal` colours, then back to `home`."""
        eff = league.effect(kind)
        pal = eff.palette(pal)
        log(f"playing {kind} ({eff.length}s)")
        self.sound(league, kind, eff)
        self.status["playing"] = eff.label or kind
        self.keepalive(force=True)
        self.use(pal)
        for d in self.scenes:
            if d.ok and d.active:
                self.safe(d.effect, eff, pal, home)
        start = time.time()
        done = self.frames(eff.pixels, eff.length, start, start + eff.length)
        if not done:
            log(f"{kind} interrupted")
            for d in self.scenes:
                self.safe(d.interrupt)
        self.use(home)
        self.fade_out()
        self.status["playing"] = None

    def sound(self, league, kind, eff):
        """The event's sound on every speaker, if sound is on and one is picked for it."""
        sc = self.cfg["sound"]
        cat = sounds.category(kind, eff)
        if not cat or not self.speakers:
            return
        if not sc.get("on"):
            log("sound: off (tick Play sounds under Sounds on the setup page's More tab)")
            return
        g = self.status.get("game")
        team = g["team"] if g else next((k for k in self.wanted() if k.startswith(league.id + ":")), None)
        ref = (sc.get("team", {}).get(team) or {}).get(cat) or sc.get("sounds", {}).get(cat, sounds.CATEGORIES[cat][1])
        if not ref or ref == "none":
            log(f"sound: none picked for {sounds.CATEGORIES[cat][0].lower()}")
            return
        if not self.play_sound(ref):
            log(f"sound: couldn't play {ref} (the file's gone, or no speaker is working)")

    def play_sound(self, ref, speaker=None):
        """Play a sound ('horn', 'custom/x.mp3') on the speakers (or one). False if it can't."""
        if not ref or ref == "none" or not sounds.path_for(ref):
            return False
        sent = False
        for d in self.speakers:
            if speaker in (None, d.id) and (d.ok or d.type == "sonos"):   # (Sonos re-checks each time)
                d.play(self.sound_url(ref, d)); sent = True
        return sent

    def sound_url(self, ref, speaker=None):
        """Where a speaker fetches this sound from us."""
        return f"{self.sound_base(speaker)}/sounds/{ref if ref.startswith('custom/') else ref + '.wav'}"

    def sound_base(self, speaker=None):
        """This server as the speakers see it: the address set on the setup page, or else this machine's
        address on the network the speaker is on (the page may be open through Home Assistant or a name
        the speakers can't use, so the browser's address is no guide)."""
        base = (self.cfg["sound"].get("url") or "").rstrip("/")
        toward = speaker.host if getattr(speaker, "type", None) == "sonos" else None   # (HA casts from the LAN)
        return base or f"http://{local_ip(toward)}:{os.environ.get('PORT') or 8080}"

    def team_frames(self, until):
        self.frames("team", 0, 0, until)   # absolute time: no jump between calls

    # ---------- ESPN ----------
    def wanted(self):
        return list(self.cfg["teams"])

    def scoreboard(self):
        games, wanted = [], self.wanted()
        for lid in sorted({k.split(":", 1)[0] for k in wanted}):
            lg = LEAGUES.get(lid)
            if not lg:
                continue
            try:
                games += lg.scoreboard(wanted)
            except Exception as e:
                log(f"{lid} scoreboard error:", e)
        return games

    def paused(self):
        """Paused from the phone (away from home): no game lights, no themes. Clears itself when it runs out."""
        p = self.state["paused_until"]
        if p and p != -1 and time.time() > p:
            self.state.update(paused_until=None)
            log("pause over: lights back on")
            return False
        return bool(p)

    def pick(self, games, now, current):
        if self.paused():
            return None
        if current:
            same = [g for g in games if g["id"] == current]
            if same:
                return same[0]
        pre = self.cfg["pregame_minutes"] * 60
        live = [g for g in games if g["state"] == "in" or (g["state"] == "pre" and g["start"] - now < pre)]
        live = [g for g in live if g["id"] != self.state["muted"]]
        return sorted(live, key=lambda g: g["rank"])[0] if live else None

    TAP_OUTLIER = 15    # s: a tap this far from your recent taps is ignored unless the next one agrees with it
    TAP_CONFIRM = 5     # s: how close the next tap must be to confirm a real change of TV delay
    TAP_KEEP = 3 * 3600  # s: taps older than this no longer count (a different stream or TV)

    def _tap_delay(self, team, got, at, ref_delay=None):
        """The delay to use after a tap measured `got` seconds: the median of your last 3 taps, so one late tap or
        wrongly matched play can't throw the delay off. Returns (delay, note), or (None, "") to ignore the tap."""
        hist = self.tap_hist.setdefault(team, {"vals": [], "odd": None})
        hist["vals"] = [(t, v) for t, v in hist["vals"] if at - t < self.TAP_KEEP]
        vals = [v for _, v in hist["vals"]]
        note = ""
        # with no recent taps, judge the tap against the delay that's set (you may have just set it by hand)
        ref = statistics.median(vals) if vals else ref_delay
        if ref is not None and abs(got - ref) > self.TAP_OUTLIER:
            odd = hist["odd"]
            if not (odd and at - odd[0] < 600 and abs(got - odd[1]) <= self.TAP_CONFIRM):
                hist["odd"] = (at, got)
                return None, ""
            hist["vals"] = [odd]   # two taps in a row agree: the TV delay really changed, start over from them
            note = " (two taps agreed, so the delay changed)"
        hist["odd"] = None
        hist["vals"] = (hist["vals"] + [(at, got)])[-3:]
        vals = [v for _, v in hist["vals"]]
        if len(vals) > 1:
            note = note or f" (middle of your last {len(vals)} taps: {', '.join(f'{v:.0f}' for v in vals)}s)"
        return round(statistics.median(vals)), note

    def match_taps(self, game):
        """Match calibration taps to the play-by-play once ESPN has posted those plays."""
        taps = self.status["taps"]
        if not taps:
            return
        lg = LEAGUES[game["league"]]
        team = game["team"]
        now = time.time()
        try:
            ps = [p for p in lg.plays(game["id"]) if lg.is_tap_play(p)]
        except Exception as e:
            log("tap matching: play-by-play unavailable:", e)
            return
        newest = ps[-1].t if ps else 0
        delay = self.cfg.delay(team)
        for tap in list(taps):
            # wait until the feed has plays after the tap (so the one you saw is posted), max 4 minutes
            if newest < tap and now - tap < 240:
                continue
            taps.remove(tap)
            cands = [p for p in ps if 0 < tap - p.t < 180]
            if not cands:
                self.status["cal_msg"] = "Couldn't find that play on the feed. Try again on another one."
                continue
            best = min(cands, key=lambda p: abs((tap - p.t) - delay))
            got = round(tap - best.t)
            where = f"{lg.period_label}{best.period} {best.clock}: {best.text[:60]}"
            new, why = self._tap_delay(team, got, tap, delay)
            if new is None:
                self.status["cal_msg"] = (f"Matched your tap to {where}, but that gives {got}s and your delay "
                                          f"is about {delay:.0f}s, so it was ignored (a late tap or the wrong play). "
                                          f"If your TV delay really changed, tap one more snap to confirm.")
                log("tap calibration:", self.status["cal_msg"])
                continue
            self.status["cal_msg"] = f"Matched your tap to {where}. Delay {delay:.0f}s -> {new}s{why}."
            self.cfg.set_delay(team, new)
            with self.state.lock:
                self.state["snap_cal_at"][team] = time.time()
                self.state.save()
            delay = float(new)
            log("tap calibration:", self.status["cal_msg"])

    # ---------- phone buttons (called from the web thread) ----------
    def tap(self):
        g = self.status["game"]
        if not g or g["state"] != "in":
            return "No game being played right now."
        self.status["taps"].append(time.time())
        self.status["cal_msg"] = "Got it. ESPN posts plays a minute or two late, so it gets matched shortly..."
        return ""

    def saw_score(self):
        g = self.status["game"]
        at = self.status["last_score_at"]
        if not (g and at and time.time() - at < 300):
            msg = "No score on the live feed in the last 5 minutes. Tap this right after a score."
            log("saw button:", msg)
            return msg
        lid, team = g["league"], g["team"]
        seen = time.time() - at   # the TV showed it this long after the scoreboard did
        delay = self.cfg.delay(team)
        with self.state.lock:
            if time.time() - self.state["snap_cal_at"].get(team, 0) < 6 * 3600:   # delay is tap-calibrated: fix the lag
                self.state["feed_lag"][lid] = round(max(0.0, min(40.0, delay - seen)), 1)
                self.state.save()
                msg = (f"Thanks. ESPN's scoreboard runs about {self.state['feed_lag'][lid]:.0f}s behind the real play; "
                       f"scores now allow for that. TV delay stays {delay:.0f}s.")
            else:
                self.cfg.set_delay(team, round(seen + self.state.feed_lag(lid)))
                msg = f"Delay for {g['abbr'] or 'this team'} set to {self.cfg.delay(team):.0f} seconds."
        log("saw button:", msg)
        return msg

    def request(self, r):
        self.requests.append(r)

    # ---------- the loop ----------
    def run_forever(self):
        while True:
            try:
                self.run()
            except Exception as e:
                log("error:", type(e).__name__, e)
                time.sleep(30)

    def run(self):
        if self.reload:
            self.load_devices()
        log(f"ready: {len(self.devices)} device(s), watching {', '.join(self.wanted()) or 'no teams yet'}")
        queue, game_id, win_until, finished = [], None, 0, False
        prev_g, memo, home, opp_pal, league = None, {}, None, None, None
        mode, win_kind, ids = "all", "win", None   # this game's team settings (see config.TEAM_DEFAULTS)
        pending, used_plays, next_pbp = [], set(), 0
        flagged, next_flags = set(), 0   # flag plays already handled (wallclock, kind)
        last_state, next_poll = None, 0
        while True:
            now = time.time()
            if self.reload:
                self.load_devices()
                if game_id and mode == "all":
                    self.use(home)
                    self.take_over(ids=ids)
                    for d in self.scenes:
                        self.safe(d.team, home)
            self.retry_failed()

            # ---- requests from the phone page ----
            while self.requests:
                r = self.requests.popleft()
                if r == "mute" and game_id:
                    self.state.update(muted=game_id)
                    queue.clear(); self.release(); game_id, win_until, self.status["game"] = None, 0, None
                    log("lights off for this game (from phone)")
                elif r == "unmute":
                    self.state.update(muted=None); next_poll = 0
                elif r == "skip":   # skip the next game (or the one on now) without waiting for it to start
                    nxt = game_id or (self.status.get("next_game") or {}).get("id")
                    if nxt:
                        self.state.update(muted=nxt)
                        log(f"skipping game {nxt} (from phone)")
                        if game_id:
                            queue.clear(); self.release(); game_id, win_until, self.status["game"] = None, 0, None
                elif r.startswith("pause:"):
                    secs = float(r[6:] or -1)
                    self.state.update(paused_until=-1 if secs < 0 else time.time() + secs)
                    queue.clear(); self.release(); game_id, win_until, self.status["game"] = None, 0, None
                    log("paused from phone " + ("until resumed" if secs < 0 else f"for {secs / 3600:.0f} h"))
                elif r == "resume":
                    self.state.update(paused_until=None); next_poll = 0
                    log("resumed from phone")
                elif r == "stop":
                    log("animation stopped from phone")
                elif r == "demo":
                    self.theme_demo(game_id)
                elif r in THEMES:   # theme preview during a game
                    self.take_over(scenes=False)
                    self.keepalive(force=True)
                    t0 = time.time()
                    self.frames(r, THEME_LENGTH, t0, t0 + THEME_LENGTH)
                    self.fade_out()
                elif r.startswith("test:"):
                    self.test_device(r[5:], game_id)
                elif r.startswith("play:"):
                    lid, _, kind = r[5:].partition(":")
                    lg = LEAGUES.get(lid)
                    if not lg:
                        continue
                    if game_id and lg is league:
                        queue.insert(0, (now, kind))
                    elif not game_id:   # no game on: show it in that league's first team's colours and go straight back
                        key = next((k for k in self.wanted() if k.startswith(lid + ":")), None)
                        try:
                            others = [t["key"] for t in lg.teams() if t["key"] != key]
                        except Exception:
                            others = []
                        pal = colors.palette(key)
                        opp = colors.palette(random.choice(others)) if others else colors.DEFAULT
                        self.take_over()
                        for d in self.scenes:
                            self.safe(d.team, pal)
                        self.play(lg, kind, opp if kind.startswith("opp_") else pal, pal)
                        self.release(pixels=not self.theme["on"])   # a theme keeps the tree: no blink back to its own mode

            # ---- scoreboard ----
            if now >= next_poll:
                in_play = game_id and self.status["game"] and self.status["game"]["state"] == "in"
                next_poll = now + (POLL_LIVE if in_play else POLL_IDLE)
                games = self.busy(self.scoreboard)
                ahead = sorted((x for x in games if x["state"] in ("pre", "in")), key=lambda x: (x["start"], x["rank"]))
                self.status["next_game"] = ahead[0] if ahead else None
                g = self.pick(games, now, game_id)
                cur = self.status["game"]
                if game_id and cur and cur["team"] not in self.wanted():
                    log(f"{cur['team']} unticked: game lights off")
                    queue.clear(); self.release(); game_id, win_until, self.status["game"] = None, 0, None
                    g = self.pick(games, now, None)
                if g and g["id"] != game_id and g["state"] in ("pre", "in"):
                    game_id, finished, league = g["id"], False, LEAGUES[g["league"]]
                    prev_g, memo = g, {}   # scores already on the board when we start aren't new
                    pending.clear(); queue.clear()
                    last_state = g["state"]
                    flagged.clear()
                    try:   # plays already on the feed (e.g. after a restart) can't be new scores or flags
                        known = league.plays(g["id"])
                        used_plays.update(p.t for p in known if p.scoring)
                        flagged.update((p.t, league.flag_kind(p)) for p in known if league.flag_kind(p))
                    except Exception:
                        pass
                    try:
                        league.teams()
                    except Exception:
                        pass
                    home, opp_pal = colors.palette(g["team"]), colors.palette(g["opp"])
                    ts = self.cfg.team(g["team"])
                    mode, ids = ts["mode"], (set(ts["devices"]) if ts["devices"] else None)
                    win_kind = "win_short" if ts["win"] == "short" else "win"
                    self.use(home)
                    if mode == "wins":
                        log(f"game day: {g['team']} vs {g['opp']} (lights only if they win)")
                    else:
                        log(f"game day: {g['team']} vs {g['opp']}, lights on")
                        self.fade_out()   # from the theme into team colours
                        if self.theme["on"]:   # the theme already saved each light's real state: keep the lights
                            self.theme["on"], self.status["theme_now"] = False, None
                            for d in self.pixels:   # (only the ones picked for this team)
                                if d.active and ids is not None and d.id not in ids:
                                    self.safe(d.release)
                        self.take_over(ids=ids)
                        for d in self.scenes:
                            self.safe(d.team, home)
                if g and g["id"] == game_id:
                    self.status["game"] = g
                    lid = league.id
                    self.match_taps(g)
                    if g["state"] == "in" and league.has_clock:
                        self.status["hist"] = [h for h in self.status["hist"] if now - h[0] < 300] + \
                                              [(now, g["clock_s"], g["period"])]
                    delay, lag = self.cfg.delay(g["team"]), self.state.feed_lag(lid)
                    if last_state == "pre" and g["state"] == "in" and mode == "all":   # kickoff / puck drop
                        when = now - lag + delay
                        log(f"{league.start_kind}, showing it in {when - now:.0f}s")
                        queue.append((when, league.start_kind)); queue.sort()
                    last_state = g["state"]
                    # either team's score works for "I saw the score": the TV delay is the same whoever scored
                    for side, abbr in (("us", g.get("abbr")), ("them", g.get("opp_abbr"))):
                        if g[side] > prev_g[side]:
                            self.status["last_score_at"] = now
                            self.status["last_score"] = (f"{abbr + ' ' if abbr else ''}+{g[side] - prev_g[side]} "
                                                         f"({g['us']}-{g['them']})")
                    for side, k, d in league.detect(prev_g, g, memo):
                        if mode == "wins":   # this team only gets a win celebration
                            continue
                        if side == "them" and not self.cfg["celebrate_opp"] and g["opp"] not in self.wanted():
                            log(f"{g['opp']}: {k} ({g['us']}-{g['them']}), opponent celebrations are off")
                            continue
                        who = g["team"] if side == "us" else g["opp"]
                        # the scoreboard updates a few seconds after the real play; the TV shows it `delay` after it
                        when = now - lag + delay
                        log(f"{who}: {k} (+{d}, {g['us']}-{g['them']}), showing it in {when - now:.0f}s")
                        queue.append((when, k)); queue.sort()
                        pending.append({"q": (when, k), "at": now, "k": k, "d": d})
                    prev_g = g
                    if pending and now >= next_pbp:   # ESPN posts plays 1-2 min late: keep looking until it does
                        next_pbp = now + 6
                        try:
                            sc = [p for p in league.plays(game_id) if p.scoring and p.t not in used_plays]
                        except Exception:
                            sc = []
                        for pd in list(pending):
                            hit = [p for p in sc if pd["at"] - 180 < p.t <= pd["at"]]
                            if hit:
                                p = hit[-1]; used_plays.add(p.t); sc.remove(p); pending.remove(pd)
                                kind = league.refine(pd["k"], p, pd["d"])   # e.g. a run that was a home run
                                after = league.after(kind)
                                lag_now = pd["at"] - (p.t + after)   # how late the scoreboard was this time
                                if 0 <= lag_now <= 20:   # longer = a replay review held the score, not normal lag
                                    with self.state.lock:
                                        self.state["feed_lag"][lid] = round(0.5 * self.state.feed_lag(lid) + 0.5 * lag_now, 1)
                                        self.state.save()
                                when = max(now, p.t + delay + after)
                                was_queued = pd["q"] in queue
                                if was_queued:
                                    queue.remove(pd["q"]); queue.append((when, kind)); queue.sort()
                                log(f"  {kind}: play posted ({p.text[:50]}); scoreboard was {lag_now:.0f}s behind, "
                                    f"{'now showing in %.0fs' % (when - now) if was_queued else 'already shown'}")
                            elif now - pd["at"] > 240:
                                pending.remove(pd)
                    if (self.cfg["flags"] and league.has_flags and mode == "all" and g["state"] == "in"
                            and now >= next_flags):
                        next_flags = now + 8
                        try:
                            fl = [(p, league.flag_kind(p)) for p in league.plays(game_id)]
                        except Exception:
                            fl = []
                        for p, k in fl:
                            if not k or (p.t, k) in flagged:
                                continue
                            flagged.add((p.t, k))
                            # ESPN posts a play ~40-80 s after it happens. A penalty shows ~5 s after the snap
                            # on TV, or as soon as we know (about when the ref announces it). A challenge is
                            # added to the play when the review ends, so that one shows when it's posted.
                            when = max(now, p.t + delay + 5) if k == "flag" else now
                            if k == "flag" and now > p.t + delay + 90:
                                log(f"  flag too old to show ({p.text[:60]})")
                                continue
                            log(f"{k}: {p.text.strip()[:70]}, showing it in {when - now:.0f}s")
                            queue.append((when, k)); queue.sort()
                    if g["final"] and not finished:
                        finished = True
                        won = g["won"] if g.get("won") is not None else g["us"] > g["them"]   # a draw fades out like a loss
                        log(f"final {g['us']}-{g['them']}: {'WIN' if won else 'draw' if g['us'] == g['them'] else 'loss'}")
                        if mode == "all":
                            queue.append((now + delay + 5, win_kind if won else "loss"))
                        elif won:
                            queue.append((now + delay + 5, win_kind))
                        else:   # wins-only team lost or drew: nothing to show
                            game_id, self.status["game"] = None, None
                elif not game_id:
                    self.status["game"] = g

            # ---- no game: theme or idle ----
            if game_id is None:
                for d in self.devices:   # left over from a game that ended while we were restarting
                    if d.saved and not d.active and d.ok:
                        self.safe(d.release)
                try:
                    if self.theme_tick():
                        continue
                except Exception as e:
                    log("theme error:", e); self.theme["on"] = False; time.sleep(5)
                time.sleep(1)
                continue

            # ---- game on, but this team only gets a win celebration: carry on as if idle ----
            if mode == "wins":
                if queue and queue[0][0] <= now:
                    _, k = queue.pop(0)
                    self.take_over(ids=ids)   # a running theme keeps the tree (its real state is already saved)
                    for d in self.scenes:
                        self.safe(d.team, home)
                    self.play(league, k, opp_pal if k.startswith("opp_") else home, home)
                    self.release(pixels=not self.theme["on"])
                    if k in ("win", "win_short"):   # (anything else was a test button)
                        game_id, self.status["game"] = None, None
                    continue
                if not self.theme_tick():
                    time.sleep(max(0.0, min(1.0, next_poll - time.time(), queue[0][0] - time.time() if queue else 1.0)))
                continue

            # ---- game on ----
            if queue and queue[0][0] <= now:
                _, k = queue.pop(0)
                theirs = k.startswith("opp_")
                self.play(league, k, opp_pal if theirs else home, home)
                if k in ("win", "win_short"):   # team colours for a while after a win, unless a theme is picked
                    win_until = time.time() + (1 if self.cfg["theme"] else self.cfg["after_win_hours"] * 3600)
                elif k == "loss":
                    self.release(); game_id, self.status["game"] = None, None
                    continue
            if win_until and time.time() > win_until:
                self.release(); game_id, win_until, self.status["game"] = None, 0, None
                continue
            self.keepalive()
            self.take_over(ids=ids)   # devices that came back / were added mid-game
            self.team_frames(min(time.time() + 1, next_poll, queue[0][0] if queue else time.time() + 1))

    # ---------- themes ----------
    def theme_tick(self):
        """Outside games: keep the chosen theme running on the pixel devices. False when no theme is on."""
        th = self.cfg["theme"]
        pl = self.poster   # Plex: what you're watching wins over the theme while it plays
        if not (th or pl) or not self.shows or self.paused():
            if self.theme["on"] and self.theme["cur"] in POSTER_LOOKS and not self.paused():
                self.fade_to_black(POSTER_FADE)   # stopped watching, no theme to go back to: dim out slowly
            if self.theme["on"]:
                self.release()
            return False
        now = time.time()
        fresh = not self.theme["on"]
        if fresh:
            self.take_over(scenes=False)
            self.theme.update(on=True, cur=None, since=0, hue=None)
            self.keepalive(force=True)
        if pl:
            cur = "intermission" if pl.get("paused") else "poster"
            for sh in self.shows.values():
                sh.poster_look = pl
        else:
            cur = th if th in THEMES else (self.theme["cur"] if self.theme["cur"] in THEMES else None)
            if th == "shuffle" and (cur is None or now - self.theme["since"] > self.cfg["shuffle_minutes"] * 60):
                cur = random.choice([k for k in THEMES if k != self.theme["cur"]])
        pkey = pl["key"] if pl else None
        if cur != self.theme["cur"] or pkey != self.theme.get("poster"):
            if {cur, self.theme["cur"]} == set(POSTER_LOOKS) and pkey == self.theme.get("poster"):
                slow = PAUSE_FADE   # paused / playing again
            elif cur in POSTER_LOOKS or self.theme["cur"] in POSTER_LOOKS:
                slow = POSTER_FADE
            else:
                slow = FADE
            if self.theme["cur"]:
                self.fade_out(slow)   # shuffle, or into / out of the poster's colours: blend into the next look
            elif fresh and cur in POSTER_LOOKS:   # the lights were off (no theme): come up from dark
                self.fade_out(slow, {d.id: [(0, 0, 0, 0)] * d.n for d in self.pixels if d.ok})
            self.theme.update(cur=cur, since=now, t0=now, poster=pkey)
            self.status["theme_now"] = ((f"Intermission: {pl['title']}" if pl.get("paused") else f"Matching {pl['title']}")
                                        if pl else THEMES[cur])
            log("theme:", self.status["theme_now"])
        ac = self.album_cols()
        mh = self.cfg["music_hue"]
        if mh in ("team", "all") and now - self.mic["at"] < 1.5:   # the music's party: Hue joins in, slowly
            cols = ac or [tuple(c[:3]) for c in BAND_COLOURS[::2]]
            for d in self.scenes:
                if d.ok:
                    self.safe(d.music, [tuple(c[:3]) for c in cols], self.bars.energy, mh == "all")
            self.theme["party"] = True
        elif self.theme.get("party"):   # music over: lamps back as they were, team lights back to the theme
            for d in self.scenes:
                if d.ok:
                    self.safe(d.music_end)   # (then the theme goes back on, below, if the team lights follow it)
            self.theme.update(party=False, hue=None)
        look = (pl["cols"], "interpolated_palette", pl.get("hue_fx")) if pl else THEME_HUE[cur]
        want = (("album",) + tuple(map(tuple, ac)) if ac else ("poster", pkey) if pl else cur) if self.cfg["theme_hue"] else None
        if self.theme.get("party"):
            want = self.theme.get("hue")   # the party has the team lights: don't put the theme over it
        if want != self.theme.get("hue") or (want and now - self.theme.get("hue_at", 0) > 600):
            def hue_look():   # every 10 min too: lights that were off at the change get it, and so on
                for d in self.scenes:
                    if d.ok and want:
                        self.safe(d.theme, (list(ac), "random_pixelated", None) if ac else look)
            self.busy(hue_look)
            self.theme.update(hue=want, hue_at=now)
        self.keepalive()
        self.take_over(scenes=False)
        self.frames(cur, THEME_LENGTH, self.theme["t0"], now + 1)
        return True

    def theme_demo(self, game_id):
        log("theme demo")
        self.take_over(scenes=False)
        self.keepalive(force=True)
        for t in THEMES:
            t0 = time.time()
            self.fade_out()
            self.status["theme_now"] = THEMES[t]
            if not self.frames(t, THEME_LENGTH, t0, t0 + 6):
                break
        self.status["theme_now"] = None
        self.fade_out()
        if not game_id:
            self.release()

    def test_device(self, dev_id, game_id):
        """Wave a rainbow along one device for 4 s so you can see which it is."""
        d = next((x for x in self.pixels if x.id == dev_id and x.ok), None)
        if not d or not self.shows.get(dev_id):
            return
        was_active = d.active
        self.safe(d.take_over)
        show = self.shows[dev_id]
        t0 = time.time()
        while time.time() - t0 < 4:
            f = show.x_rainbow(time.time() - t0, 4)
            self.last_frame[d.id] = f
            self.safe(d.frame, f)
            time.sleep(1 / FPS)
        self.fade_out()
        if not was_active and not game_id and not self.theme["on"]:
            self.safe(d.release)


def local_ip(toward=None):
    """This machine's address on the way to `toward` (a speaker), or on the default route. No packets are sent."""
    for host in ([toward] if toward else []) + ["192.0.2.1"]:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((str(host).split("://")[-1].split("/")[0].split(":")[0], 9))
                return s.getsockname()[0]
        except OSError:
            continue
    return "127.0.0.1"
