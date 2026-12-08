"""ESPN's public (unofficial, undocumented) site API: scoreboard, play-by-play, teams.

It can change without notice; everything here fails soft (no game found) rather than crashing.
"""
import collections
import datetime
import threading

from .. import colors
from ..util import http_json

BASE = "https://site.api.espn.com/apis/site/v2/sports/"


def ts(iso):
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


class Play:
    __slots__ = ("t", "clock", "period", "scoring", "text", "type")

    def __init__(self, t, clock, period, scoring, text, type):
        self.t, self.clock, self.period, self.scoring, self.text, self.type = t, clock, period, scoring, text, type

    def __repr__(self):
        return f"Play({self.t}, {self.period} {self.clock}, {self.type}, {self.text[:30]!r})"


class League:
    id = "?"
    name = "?"
    sport = "?"                # grouping for the setup page ("Football", "Soccer" ...)
    path = "?"                 # e.g. "football/nfl"
    scoreboard_query = ""      # extra query string for the scoreboard (e.g. all FBS games)
    teams_query = ""
    key_field = "abbreviation"  # team field used in team keys ("id" where abbreviations clash)
    period_label = "Q"
    periods = 4                # regulation periods; more = overtime
    has_clock = True           # False: no game clock (baseball)
    clock_up = False           # True: the clock counts up (soccer)
    start_kind = "kickoff"     # effect when the game starts
    tap_label = "I saw the snap"   # None: no tap calibration for this sport
    tap_help = "Tap the instant you see the ball snapped on TV."
    events = {}                # kind -> effects.Effect (our team); opponent kinds are "opp_" + kind
    opp_length = {}            # kind -> shorter length for opponent scores
    after_play = {}            # kind -> seconds from the play's wallclock until the score is visible on TV
    test_buttons = []          # [(kind, label)] for the phone page
    has_flags = False          # flag_kind() spots penalty / challenge flags in the play-by-play

    def __init__(self):
        self._teams, self._lock = None, threading.Lock()
        self._clash = set()   # abbreviations two teams share in this league (Dundee / Dundee United: "DUN")

    def key(self, t):
        """Team key, e.g. "nfl:SEA". Where two teams share an abbreviation, both get their ESPN id added
        ("sco.1:DUN-1234"), so every other team keeps the plain key it always had."""
        v = str(t.get(self.key_field) or t.get("id"))
        if self.key_field == "abbreviation" and v in self._clash:
            v = f"{v}-{t.get('id')}"
        return f"{self.id}:{v}"

    # ---- what a score change means ----
    def classify(self, delta):
        raise NotImplementedError

    def detect(self, prev, g, memo):
        """Events between two scoreboard polls of the same game: [(side, kind, delta)], side "us" | "them",
        opponent kinds prefixed "opp_". memo is a dict kept for the whole game (for running state).
        Default: every score change is an event, classified by its size."""
        out = []
        for side, new, old in (("us", g["us"], prev["us"]), ("them", g["them"], prev["them"])):
            if new > old:
                k = self.classify(new - old)
                out.append((side, k if side == "us" else "opp_" + k, new - old))
        return out

    def refine(self, kind, play, delta):
        """Once the scoring play is on the play-by-play: a better kind for it (e.g. run -> home run)."""
        return kind

    def effect(self, kind):
        """Effect for kind ('td', 'opp_td', 'kickoff', 'win' ...)."""
        from ..effects import COMMON, Effect
        if kind in COMMON:
            return COMMON[kind]
        base = kind[4:] if kind.startswith("opp_") else kind
        e = self.events[base]
        if kind.startswith("opp_"):
            return Effect(e.pixels, self.opp_length.get(base, e.length), e.hue, e.sparkle, e.room, "Their " + e.label.lower())
        return e

    def after(self, kind):
        """Seconds from a play's wallclock until it is visible on TV (0 for kinds we know nothing about)."""
        return self.after_play.get(kind[4:] if kind.startswith("opp_") else kind, 0)

    def is_tap_play(self, p):
        """Plays a calibration tap can be matched to."""
        return True

    def flag_kind(self, p):
        """Flag effect for a play ('flag', 'challenge') or None. Leagues without flags: always None."""
        return None

    # ---- ESPN ----
    def url(self, what, query=""):
        u = BASE + self.path + "/" + what
        return u + (("&" if "?" in u else "?") + query if query else "")

    def team_filter(self, teams):
        return teams

    def teams(self):
        """[{key, abbr, name, logo}] (cached). Also teaches colours.py the ESPN team colours."""
        with self._lock:
            if self._teams is None:
                d = http_json(self.url("teams", self.teams_query), timeout=15)
                raw = [x["team"] for x in d["sports"][0]["leagues"][0]["teams"]]
                seen = collections.Counter(t.get(self.key_field) for t in raw)
                self._clash = {str(v) for v, n in seen.items() if n > 1}
                out = []
                for t in raw:
                    key = self.key(t)
                    colors.learn(key, t.get("color"), t.get("alternateColor"))
                    out.append({"key": key, "abbr": t.get("abbreviation", ""), "name": t["displayName"],
                                "logo": (t.get("logos") or [{}])[0].get("href", ""), "id": str(t.get("id")),
                                "color": "#" + (t.get("color") or "444444")})
                self._teams = sorted(self.team_filter(out), key=lambda t: t["name"])
            return self._teams

    def scoreboard(self, wanted):
        """Games involving any team key in `wanted` (priority list). One entry per (game, our team)."""
        try:   # so teams with a shared abbreviation get the same keys here as on the teams list
            self.teams()
        except Exception:
            pass
        d = http_json(self.url("scoreboard", self.scoreboard_query), timeout=10)
        games = []
        for e in d.get("events", []):
            c = e["competitions"][0]
            comp = {self.key(t["team"]): t for t in c["competitors"]}
            for key in wanted:
                if key not in comp:
                    continue
                opp_key, opp = next((k, t) for k, t in comp.items() if k != key)
                st = c["status"]["type"]
                colors.learn(opp_key, opp["team"].get("color"), opp["team"].get("alternateColor"))
                colors.learn(key, comp[key]["team"].get("color"), comp[key]["team"].get("alternateColor"))
                games.append({
                    "id": e["id"], "league": self.id, "team": key, "rank": wanted.index(key),
                    "abbr": comp[key]["team"].get("abbreviation", ""), "opp_abbr": opp["team"].get("abbreviation", ""),
                    "opp": opp_key,
                    "start": ts(e["date"]), "state": st["state"], "final": st.get("completed", False),
                    "clock": st.get("shortDetail", ""), "clock_s": float(c["status"].get("clock") or 0),
                    "period": int(c["status"].get("period") or 0),
                    "us": int(comp[key].get("score") or 0), "them": int(opp.get("score") or 0),
                    # who won, when ESPN says (a cup tie level after extra time is won on penalties)
                    "won": comp[key].get("winner") if st.get("completed") else None,
                    # live games: the latest play, straight away (baseball uses it to spot home runs)
                    "last_play": ((c.get("situation") or {}).get("lastPlay") or {}).get("text", ""),
                })
        return games

    def plays(self, event_id):
        """Plays with a wallclock, oldest first (drives for football, plays, or soccer key events)."""
        d = http_json(self.url("summary?event=" + str(event_id)), timeout=10)
        raw = []
        dr = d.get("drives") or {}
        for drive in (dr.get("previous") or []) + ([dr["current"]] if dr.get("current") else []):
            raw += drive.get("plays", [])
        raw += d.get("plays") or []
        raw += d.get("keyEvents") or []
        seen, out = set(), []
        for p in raw:
            if p.get("id") in seen or not p.get("wallclock"):
                continue
            seen.add(p.get("id"))
            ty = p.get("type") or {}
            out.append(Play(ts(p["wallclock"]), (p.get("clock") or {}).get("displayValue", ""),
                            (p.get("period") or {}).get("number", 0), bool(p.get("scoringPlay")),
                            (p.get("text") or "").strip(),
                            (ty.get("type") or ty.get("abbreviation") or ty.get("text") or "").lower()))
        return sorted(out, key=lambda p: p.t)
