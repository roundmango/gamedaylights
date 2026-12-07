"""End-to-end game loop with a scripted scoreboard and a preview device (no network, no real lights)."""
import tempfile
import threading
import time
import unittest
from pathlib import Path

from gamedaylights import engine as eng
from gamedaylights.config import Config, State
from gamedaylights.leagues import LEAGUES, NFL
from gamedaylights.leagues.espn import Play


class ScriptedNFL(NFL):
    def __init__(self, script, plays):
        super().__init__()
        self.script, self._plays, self.t0 = script, plays, time.time()

    def teams(self):
        return [{"key": "nfl:SEA", "abbr": "SEA", "name": "Seattle", "logo": ""}]

    def scoreboard(self, wanted):
        el = time.time() - self.t0
        state, us, them, final = [s for t, *s in self.script if t <= el][-1]
        return [{"id": "g1", "league": "nfl", "team": "nfl:SEA", "rank": 0, "abbr": "SEA", "opp_abbr": "DAL",
                 "opp": "nfl:DAL", "start": self.t0 + 60, "state": state, "final": final, "clock": "",
                 "clock_s": 900, "period": 1, "us": us, "them": them}]

    def plays(self, event_id):
        el = time.time() - self.t0
        return [p for posted, p in self._plays(self.t0) if posted <= el]


class TestGameLoop(unittest.TestCase):
    def test_scores_timed_to_tv(self):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(teams=["nfl:SEA"], devices=[{"id": "p", "type": "preview", "leds": 30}], delay={"default": 1.0})
        state["feed_lag"]["nfl"] = 0.0
        script = [(0, "pre", 0, 0, False), (0.5, "in", 0, 0, False), (2.5, "in", 7, 0, False),
                  (4.0, "in", 7, 3, False), (5.5, "post", 7, 3, True)]
        # (posted on the feed at, play): our TD happened 9 s before the scoreboard showed it (at 2.5)
        plays = lambda t0: [(2.4, Play(t0 + 2.5 - 9, "1:00", 1, True, "SEA touchdown", "td"))]
        lg = ScriptedNFL(script, plays)
        old = LEAGUES["nfl"]
        LEAGUES["nfl"] = lg
        eng.POLL_LIVE = eng.POLL_IDLE = 0.2
        e = eng.Engine(cfg, state)
        played = []

        def fake_play(league, kind, pal, home):
            played.append((round(time.time() - lg.t0, 1), kind, pal["base"]))
        e.play = fake_play
        try:
            threading.Thread(target=e.run, daemon=True).start()
            time.sleep(13)
        finally:
            LEAGUES["nfl"] = old
        kinds = [k for _, k, _ in played]
        self.assertEqual(kinds, ["kickoff", "td", "opp_fg", "win"], played)
        at = {k: t for t, k, _ in played}
        self.assertAlmostEqual(at["kickoff"], 0.5 + 1.0, delta=0.4)   # seen at 0.5, on TV 1 s later
        # TD refined from the play-by-play: wallclock -6.5 + after_play 6 + delay 1 = 0.5, already due
        self.assertAlmostEqual(at["td"], 2.5, delta=0.4)
        # scoreboard was 2.5 - (-6.5 + 6) = 3 s late -> feed_lag EMA from 0 = 1.5
        self.assertAlmostEqual(state.feed_lag("nfl"), 1.5, delta=0.25)   # polls are 0.2 s apart
        # their FG (no play posted): 4.0 - 1.5 lag + 1 delay = 3.5 -> due at once
        self.assertAlmostEqual(at["opp_fg"], 4.0, delta=0.4)
        self.assertAlmostEqual(at["win"], 5.5 + 1.0 + 5, delta=0.6)
        opp_base = [p for _, k, p in played if k == "opp_fg"][0]
        self.assertNotEqual(opp_base, [p for _, k, p in played if k == "td"][0])
        self.assertTrue(e.pixels[0].active)


if __name__ == "__main__":
    unittest.main()
