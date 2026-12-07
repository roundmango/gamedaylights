"""Per-league score detection (no network)."""
import tempfile
import threading
import time
import unittest
from pathlib import Path

from gamedaylights import engine as eng
from gamedaylights.config import Config, State
from gamedaylights.leagues import LEAGUES, MLB, NBA, NCAAF, NFL, Soccer, league_of
from gamedaylights.leagues.espn import Play


def game(us, them, period=1, clock=600.0, state="in", last_play=""):
    return {"us": us, "them": them, "period": period, "clock_s": clock, "state": state, "last_play": last_play}


def run(league, polls):
    """Feed successive scoreboard polls through detect; returns every event."""
    memo, out = {}, []
    prev = polls[0]
    for g in polls[1:]:
        out += league.detect(prev, g, memo)
        prev = g
    return out


class TestDefault(unittest.TestCase):
    def test_nfl_each_score(self):
        ev = run(NFL(), [game(0, 0), game(7, 0), game(7, 3), game(9, 3)])
        self.assertEqual(ev, [("us", "td", 7), ("them", "opp_fg", 3), ("us", "two", 2)])

    def test_ncaaf_is_nfl_keyed_by_id(self):
        lg = NCAAF()
        self.assertEqual(lg.classify(3), "fg")
        self.assertEqual(lg.key_field, "id")
        self.assertIn("groups=80", lg.url("scoreboard", lg.scoreboard_query))

    def test_league_of_soccer_key(self):
        self.assertEqual(league_of("eng.1:ARS").id, "eng.1")
        self.assertEqual(league_of("uefa.champions:RMA").name, "Champions League")

    def test_after_play(self):
        nfl = LEAGUES["nfl"]
        self.assertEqual(nfl.after("opp_td"), 6)
        self.assertEqual(nfl.after("unknown"), 0)


class TestNBA(unittest.TestCase):
    def test_lead_changes_only(self):
        polls = [game(0, 0), game(2, 0),   # first basket: no change of lead
                 game(2, 3),               # they take the lead
                 game(5, 3),               # we take it back
                 game(5, 5), game(7, 5)]   # tied, then ahead again: same leader as before the tie, no event
        self.assertEqual(run(NBA(), polls), [("them", "opp_lead", 3), ("us", "lead", 3)])

    def test_run_fires_once(self):
        polls = [game(10, 12), game(12, 12), game(14, 12), game(17, 12), game(19, 12), game(21, 12),
                 game(21, 14), game(23, 14)]
        ev = run(NBA(), polls)
        # they led 12-10 before the tie, so going ahead 14-12 is a lead change
        self.assertIn(("us", "lead", 2), ev)
        self.assertEqual([e for e in ev if e[1] == "run"], [("us", "run", 9)])   # 2+2+3+2 = 9 >= 8, once
        self.assertEqual(len([e for e in ev if "run" in e[1]]), 1)   # 2 more after their basket: new run, not 8 yet

    def test_opponent_run(self):
        polls = [game(20, 10)] + [game(20, 10 + 3 * k) for k in range(1, 4)]
        self.assertEqual(run(NBA(), polls), [("them", "opp_run", 9)])

    def test_buzzer_beater(self):
        polls = [game(50, 50, period=2, clock=1.4), game(53, 50, period=2, clock=0.0)]
        self.assertEqual(run(NBA(), polls), [("us", "buzzer", 3)])

    def test_no_buzzer_across_periods(self):
        # free throws shot with the clock already at 0 are not a buzzer-beater
        polls = [game(50, 52, period=2, clock=0.0), game(51, 52, period=2, clock=0.0)]
        self.assertEqual(run(NBA(), polls), [])

    def test_taps_match_any_basket(self):
        lg = NBA()
        self.assertTrue(lg.is_tap_play(Play(0, "", 1, True, "Durant makes jumper", "jump shot")))
        self.assertFalse(lg.is_tap_play(Play(0, "", 1, False, "Durant misses jumper", "jump shot")))


class TestMLB(unittest.TestCase):
    def test_scoreboard_last_play_spots_homers(self):
        lg = MLB()
        ev = run(lg, [game(0, 0), game(1, 0, last_play="Simpson singled to center, Diaz scored."),
                      game(3, 0, last_play="Hicks homered to right center (411 feet), Caminero scored."),
                      game(3, 4, last_play="Frelick homered to center, Pratt, Turang and Bauers scored.")])
        self.assertEqual(ev, [("us", "run", 1), ("us", "hr", 2), ("them", "opp_grandslam", 4)])

    def test_refine_from_play_by_play(self):
        lg = MLB()
        homer = Play(0, "", 3, True, "Frelick homered to center (408 feet).", "play-result")
        single = Play(0, "", 3, True, "Pratt singled to right, Turang scored.", "play-result")
        self.assertEqual(lg.refine("run", homer, 1), "hr")
        self.assertEqual(lg.refine("opp_run", homer, 4), "opp_grandslam")
        self.assertEqual(lg.refine("run", single, 1), "run")

    def test_pitch_taps(self):
        lg = MLB()
        self.assertTrue(lg.is_tap_play(Play(0, "", 1, False, "Pitch 2 : Strike 2 Foul", "foul-ball")))
        self.assertFalse(lg.is_tap_play(Play(0, "", 1, False, "Start Inning", "start-inning")))


class TestSoccer(unittest.TestCase):
    def test_goal_is_a_big_burst(self):
        lg = LEAGUES["eng.1"]
        self.assertEqual(lg.classify(1), "goal")
        self.assertEqual(lg.effect("goal").pixels, "touchdown")
        self.assertTrue(lg.clock_up)
        self.assertTrue(lg.is_tap_play(Play(0, "", 2, False, "Second Half begins", "start-2nd-half")))
        self.assertFalse(lg.is_tap_play(Play(0, "", 2, False, "Yellow card", "yellow-card")))

    def test_draw_fades_like_a_loss(self):
        lg = ScriptedSoccer([(0, "in", 0, 0, False), (0.6, "in", 1, 0, False), (1.2, "in", 1, 1, False),
                             (1.8, "post", 1, 1, True)])
        kinds = play_script(lg)
        self.assertEqual(kinds, ["goal", "opp_goal", "loss"])


class ScriptedSoccer(Soccer):
    def __init__(self, script):
        super().__init__("eng.1", "Premier League")
        self.script, self.t0 = script, time.time()

    def teams(self):
        return [{"key": "eng.1:EVE", "abbr": "EVE", "name": "Everton", "logo": ""}]

    def scoreboard(self, wanted):
        el = time.time() - self.t0
        state, us, them, final = [s for t, *s in self.script if t <= el][-1]
        return [{"id": "s1", "league": "eng.1", "team": "eng.1:EVE", "rank": 0, "abbr": "EVE", "opp_abbr": "FUL",
                 "opp": "eng.1:FUL", "start": self.t0 - 600, "state": state, "final": final, "clock": "",
                 "clock_s": 600, "period": 1, "us": us, "them": them, "last_play": ""}]

    def plays(self, event_id):
        return []


def play_script(lg, seconds=7.8):   # full time + 5 s before the final effect
    d = Path(tempfile.mkdtemp())
    cfg, state = Config(d / "config.json"), State(d / "state.json")
    cfg.update(teams=["eng.1:EVE"], devices=[{"id": "p", "type": "preview", "leds": 20}], delay={"default": 0.0})
    state["feed_lag"]["eng.1"] = 0.0
    old = LEAGUES["eng.1"]
    LEAGUES["eng.1"] = lg
    eng.POLL_LIVE = eng.POLL_IDLE = 0.2
    e = eng.Engine(cfg, state)
    played = []
    e.play = lambda league, kind, pal, home: played.append(kind)
    try:
        threading.Thread(target=e.run, daemon=True).start()
        time.sleep(seconds)
    finally:
        LEAGUES["eng.1"] = old
    return played


class TestKeyClash(unittest.TestCase):
    def test_shared_abbreviation_gets_unique_keys(self):
        from unittest import mock
        from gamedaylights.leagues import Soccer
        from gamedaylights.leagues import espn
        teams = {"sports": [{"leagues": [{"teams": [
            {"team": {"id": "261", "abbreviation": "DUN", "displayName": "Dundee"}},
            {"team": {"id": "264", "abbreviation": "DUN", "displayName": "Dundee United"}},
            {"team": {"id": "256", "abbreviation": "CEL", "displayName": "Celtic"}}]}]}]}
        board = {"events": [{"id": "e1", "date": "2026-12-07T15:00Z", "competitions": [{
            "status": {"type": {"state": "in"}, "period": 1}, "competitors": [
                {"score": "1", "team": {"id": "264", "abbreviation": "DUN"}},
                {"score": "0", "team": {"id": "256", "abbreviation": "CEL"}}]}]}]}
        lg = Soccer("sco.1", "Scottish Premiership")
        with mock.patch.object(espn, "http_json", side_effect=lambda url, **k: teams if "/teams" in url else board):
            keys = [t["key"] for t in lg.teams()]
            self.assertEqual(sorted(keys), ["sco.1:CEL", "sco.1:DUN-261", "sco.1:DUN-264"])
            g = lg.scoreboard(["sco.1:DUN-264"])
        self.assertEqual((g[0]["team"], g[0]["opp"], g[0]["us"]), ("sco.1:DUN-264", "sco.1:CEL", 1))


if __name__ == "__main__":
    unittest.main()
