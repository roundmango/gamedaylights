"""ESPN's public (unofficial, undocumented) site API: scoreboard, play-by-play, teams.

It can change without notice; everything here fails soft (no game found) rather than crashing.
"""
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
    path = "?"                 # e.g. "football/nfl"
    period_label = "Q"
    start_kind = "kickoff"     # effect when the game starts
    tap_label = "I saw the snap"
    tap_help = "Tap the instant you see the ball snapped on TV."
    events = {}                # kind -> effects.Effect (our team); opponent kinds are "opp_" + kind
    opp_length = {}            # kind -> shorter length for opponent scores
    after_play = {}            # kind -> seconds from the play's wallclock until the score is visible on TV
    test_buttons = []          # [(kind, label)] for the phone page

    def __init__(self):
        self._teams, self._lock = None, threading.Lock()

    def classify(self, delta):
        raise NotImplementedError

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

    def is_tap_play(self, p):
        """Plays a 'snap' tap can be matched to."""
        return True

    # ---- ESPN ----
    def url(self, what):
        return BASE + self.path + "/" + what

    def teams(self):
        """[{key, abbr, name, logo}] (cached). Also teaches colours.py the ESPN team colours."""
        with self._lock:
            if self._teams is None:
                d = http_json(self.url("teams"), timeout=10)
                out = []
                for x in d["sports"][0]["leagues"][0]["teams"]:
                    t = x["team"]
                    key = f"{self.id}:{t['abbreviation']}"
                    colors.learn(key, t.get("color"), t.get("alternateColor"))
                    out.append({"key": key, "abbr": t["abbreviation"], "name": t["displayName"],
                                "logo": (t.get("logos") or [{}])[0].get("href", ""),
                                "color": "#" + (t.get("color") or "444444")})
                self._teams = sorted(out, key=lambda t: t["name"])
            return self._teams

    def scoreboard(self, wanted):
        """Games involving any team key in `wanted` (priority list). One entry per (game, our team)."""
        d = http_json(self.url("scoreboard"), timeout=10)
        games = []
        for e in d.get("events", []):
            c = e["competitions"][0]
            comp = {f"{self.id}:{t['team']['abbreviation']}": t for t in c["competitors"]}
            for key in wanted:
                if key not in comp:
                    continue
                opp_key, opp = next((k, t) for k, t in comp.items() if k != key)
                st = c["status"]["type"]
                colors.learn(opp_key, opp["team"].get("color"), opp["team"].get("alternateColor"))
                colors.learn(key, comp[key]["team"].get("color"), comp[key]["team"].get("alternateColor"))
                games.append({
                    "id": e["id"], "league": self.id, "team": key, "rank": wanted.index(key),
                    "abbr": key.split(":")[1], "opp_abbr": opp["team"]["abbreviation"], "opp": opp_key,
                    "start": ts(e["date"]), "state": st["state"], "final": st.get("completed", False),
                    "clock": st.get("shortDetail", ""), "clock_s": float(c["status"].get("clock") or 0),
                    "period": int(c["status"].get("period") or 0),
                    "us": int(comp[key].get("score") or 0), "them": int(opp.get("score") or 0),
                })
        return games

    def plays(self, event_id):
        """Plays with a wallclock, oldest first."""
        d = http_json(self.url("summary?event=" + str(event_id)), timeout=10)
        raw = []
        dr = d.get("drives") or {}
        for drive in (dr.get("previous") or []) + ([dr["current"]] if dr.get("current") else []):
            raw += drive.get("plays", [])
        raw += d.get("plays") or []
        seen, out = set(), []
        for p in raw:
            if p.get("id") in seen or not p.get("wallclock"):
                continue
            seen.add(p.get("id"))
            out.append(Play(ts(p["wallclock"]), (p.get("clock") or {}).get("displayValue", ""),
                            (p.get("period") or {}).get("number", 0), bool(p.get("scoringPlay")),
                            (p.get("text") or "").strip(), ((p.get("type") or {}).get("abbreviation") or
                                                            (p.get("type") or {}).get("text") or "").lower()))
        return sorted(out, key=lambda p: p.t)
