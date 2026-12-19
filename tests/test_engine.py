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
        state, us, them, final, *won = [s for t, *s in self.script if t <= el][-1]
        return [{"won": won[0] if won else None, "id": "g1", "league": "nfl", "team": "nfl:SEA", "rank": 0, "abbr": "SEA", "opp_abbr": "DAL",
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


class TestTeamSettings(unittest.TestCase):
    def run_game(self, cfg, state, script, secs=9):
        lg = ScriptedNFL(script, lambda t0: [])
        old, LEAGUES["nfl"] = LEAGUES["nfl"], lg
        eng.POLL_LIVE = eng.POLL_IDLE = 0.2
        e = eng.Engine(cfg, state)
        played, active = [], []

        def fake_play(league, kind, pal, home):
            played.append((round(time.time() - lg.t0, 1), kind))
            active.append(sorted(d.id for d in e.devices if d.active))
        e.play = fake_play
        try:
            threading.Thread(target=e.run, daemon=True).start()
            time.sleep(secs)
        finally:
            LEAGUES["nfl"] = old
        return e, played, active

    def setup_cfg(self, **team):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(teams=["nfl:SEA"], delay={"default": 1.0},
                   devices=[{"id": "p", "type": "preview", "leds": 30}, {"id": "q", "type": "preview", "leds": 30}])
        cfg.set_team("nfl:SEA", **team)
        state["feed_lag"]["nfl"] = 0.0
        return cfg, state

    def test_wins_only_short_on_chosen_lights(self):
        cfg, state = self.setup_cfg(mode="wins", win="short", devices=["q"])
        script = [(0, "pre", 0, 0, False), (0.5, "in", 0, 0, False), (1.5, "in", 7, 0, False),
                  (2.0, "in", 7, 3, False), (2.5, "post", 7, 3, True)]
        e, played, active = self.run_game(cfg, state, script)
        self.assertEqual([k for _, k in played], ["win_short"], played)   # no kickoff, no scores
        self.assertEqual(active, [["q"]])                                  # only the lights picked
        self.assertFalse(any(d.active for d in e.devices))                 # handed back afterwards

    def test_wins_only_loss_does_nothing(self):
        cfg, state = self.setup_cfg(mode="wins")
        script = [(0, "pre", 0, 0, False), (0.5, "in", 0, 7, False), (1.0, "post", 0, 7, True)]
        e, played, _ = self.run_game(cfg, state, script, secs=5)
        self.assertEqual(played, [])
        self.assertFalse(any(d.active for d in e.devices))

    def test_team_delay(self):
        cfg, state = self.setup_cfg(watch="antenna")   # antenna preset is 6 s, the default here is 1 s
        self.assertEqual(cfg.delay("nfl:SEA"), 6.0)
        self.assertEqual(cfg.delay("nfl:DAL"), 1.0)
        cfg.apply_preset("streaming")                    # a new default keeps the antenna team's own delay
        self.assertEqual(cfg.delay("nfl:SEA"), 6.0)
        cfg.set_team("nfl:SEA", watch=None)
        self.assertEqual(cfg.delay("nfl:SEA"), cfg.delay("nfl:DAL"))

    def test_shootout_win(self):
        cfg, state = self.setup_cfg()
        # level after extra time, but ESPN marks us the winner (penalties)
        script = [(0, "pre", 0, 0, False), (0.5, "in", 0, 0, False), (1.0, "post", 1, 1, True, True)]
        _, played, _ = self.run_game(cfg, state, script, secs=8)
        self.assertEqual([k for _, k in played][-1:], ["win"], played)
    def test_skip_next_game_and_pause(self):
        cfg, state = self.setup_cfg()
        script = [(0, "pre", 0, 0, False), (0.5, "in", 0, 0, False), (1.5, "in", 7, 0, False),
                  (2.5, "post", 7, 0, True)]
        state.update(muted="g1")            # skipped from the phone before it started
        e, played, _ = self.run_game(cfg, state, script, secs=4)
        self.assertEqual(played, [])
        self.assertFalse(any(d.active for d in e.devices))

    def test_pause_runs_out(self):
        cfg, state = self.setup_cfg()
        e = eng.Engine(cfg, state)
        state.update(paused_until=-1)
        self.assertTrue(e.paused())
        state.update(paused_until=time.time() - 1)   # a 1-day pause that has ended
        self.assertFalse(e.paused())
        self.assertIsNone(state["paused_until"])
        state.update(paused_until=-1)                 # paused: a live game is ignored
        self.assertIsNone(e.pick([{"id": "x", "state": "in", "rank": 0, "start": 0}], time.time(), None))


class TestFade(unittest.TestCase):
    def test_effect_end_blends_into_what_comes_next(self):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(devices=[{"id": "p", "type": "preview", "leds": 10}])
        e = eng.Engine(cfg, state)
        e.load_devices()
        dev = e.pixels[0]
        dev.take_over()
        white, red = [(255, 255, 255, 0)] * 10, [(255, 0, 0, 0)] * 10
        e.last_frame["p"] = white
        e.fade_out()
        e.shows["p"].solid = lambda s, length: red
        e.draw("solid", 0)
        self.assertGreater(int(dev.last[2:4], 16), 200)            # starts at what was showing
        e.fade["t0"] -= eng.FADE / 2
        e.draw("solid", 0)
        self.assertTrue(60 < int(dev.last[2:4], 16) < 200)          # halfway
        e.fade["t0"] -= eng.FADE
        e.draw("solid", 0)
        self.assertEqual(int(dev.last[2:4], 16), 0)                 # then just the new picture


if __name__ == "__main__":
    unittest.main()


class TestThemeBrightness(unittest.TestCase):
    def test_slider_dims_only_its_own_look(self):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(devices=[{"id": "p", "type": "preview", "leds": 30}], theme_brightness={"x_warm": 0.25, "poster": 0.5})
        e = eng.Engine(cfg, state)
        self.assertEqual(e.look_brightness("x_warm"), 0.25)
        self.assertEqual(e.look_brightness("x_candy"), 1.0)      # no setting: as designed
        self.assertEqual(e.look_brightness("intermission"), 0.5)  # the Plex looks share one
        self.assertEqual(e.look_brightness("td"), 1.0)           # game effects are never dimmed
        cfg.update(theme_brightness={"x_warm": 0})
        self.assertEqual(e.look_brightness("x_warm"), 0.05)      # never fully dark
