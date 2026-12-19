"""Sports leagues. Each maps score changes to effects and knows how to calibrate the TV delay."""
import datetime

from ..effects import RED_FLAG, YELLOW_FLAG, Effect
from ..util import http_json, log
from .espn import League


class NFL(League):
    id, name, sport, path = "nfl", "NFL", "Football", "football/nfl"
    period_label = "Q"
    start_kind = "kickoff"
    tap_label, tap_help = "Snap!", "Tap the instant you see the ball snapped on TV. Do it on 2-3 plays."
    events = {
        "td": Effect("touchdown", 15, hue=10, sparkle=True, room=4, label="Touchdown"),
        "fg": Effect("field_goal", 6, hue=4, room=2, label="Field goal"),
        "pat": Effect("pulse", 2.5, hue=2, label="Extra point"),
        "two": Effect("pulse", 4, hue=3, room=2, label="Two-point / safety"),
        "kickoff": Effect("kickoff", 10, hue=7, label="Kickoff"),
        "flag": Effect("flag", 5, hue=2, label="Penalty flag", color=YELLOW_FLAG),
        "challenge": Effect("flag", 7, hue=4, label="Challenge flag", color=RED_FLAG),
    }
    opp_length = {"td": 12, "fg": 5, "pat": 2, "two": 3}
    # seconds from the snap until the score is visible on TV (ball crosses the line / kick goes through)
    after_play = {"td": 6, "fg": 4, "pat": 3, "two": 5}
    test_buttons = [("td", "Touchdown"), ("fg", "Field goal"), ("kickoff", "Kickoff"), ("opp_td", "Their touchdown"),
                    ("flag", "Penalty flag"), ("challenge", "Challenge flag")]
    has_flags = True

    def flag_kind(self, p):
        """'challenge' for a coach's challenge, 'flag' for a penalty, else None. Scoring plays are left to
        the score effect (a flag on the extra point isn't worth a second show)."""
        if p.scoring:
            return None
        if "challenged" in p.text.lower():
            return "challenge"
        if "PENALTY" in p.text.upper() or p.type in ("penalty", "pen"):
            return "flag"
        return None

    def classify(self, delta):
        return "td" if delta >= 6 else "fg" if delta == 3 else "two" if delta == 2 else "pat"

    def is_tap_play(self, p):
        # only real snaps and kicks: not timeouts, the two-minute warning or end-of-quarter lines
        t = p.text.lower()
        return not any(w in t for w in ("timeout", "two-minute warning", "two minute warning")) and not t.startswith("end ")


class NCAAF(NFL):
    """College football: NFL rules, every FBS game. Teams are keyed by ESPN id (abbreviations clash)."""
    id, name, path = "ncaaf", "College football (FBS)", "football/college-football"
    scoreboard_query = "groups=80&limit=300"
    teams_query = "limit=1000"
    key_field = "id"

    def team_filter(self, teams):
        """ESPN's team list has every division; keep FBS (ids from the core API), or all if that fails."""
        now = datetime.date.today()
        season = now.year if now.month >= 3 else now.year - 1
        try:
            d = http_json("https://sports.core.api.espn.com/v2/sports/football/leagues/college-football/"
                          f"seasons/{season}/types/2/groups/80/teams?limit=300", timeout=15)
            ids = {i["$ref"].split("/teams/")[1].split("?")[0] for i in d.get("items", [])}
        except Exception as e:
            log("college football: FBS list unavailable, showing every team:", e)
            return teams
        return [t for t in teams if t["id"] in ids] or teams


class NHL(League):
    id, name, sport, path = "nhl", "NHL", "Hockey", "hockey/nhl"
    period_label = "P"
    periods = 3
    start_kind = "puckdrop"
    tap_label, tap_help = "Puck drop!", "Tap the instant you see a faceoff puck drop on TV. Do it on 2-3 faceoffs."
    events = {
        "goal": Effect("goal", 15, hue=10, sparkle=True, room=4, label="Goal"),
        "puckdrop": Effect("kickoff", 10, hue=7, label="Puck drop"),
    }
    opp_length = {"goal": 10}
    after_play = {"goal": 0}   # the goal's wallclock is the goal itself
    test_buttons = [("goal", "Goal"), ("puckdrop", "Puck drop"), ("opp_goal", "Their goal")]

    def classify(self, delta):
        return "goal"

    def is_tap_play(self, p):
        return p.type == "faceoff"


class NBA(League):
    """Basketball scores all the time, so not every basket: taking the lead, big runs, buzzer-beaters."""
    id, name, sport, path = "nba", "NBA", "Basketball", "basketball/nba"
    period_label = "Q"
    start_kind = "tipoff"
    tap_label, tap_help = "Basket!", "Tap the instant you see any basket go in (either team). Do it on 2-3 baskets."
    RUN = 8   # unanswered points that make a run
    events = {
        "tipoff": Effect("kickoff", 10, hue=7, label="Tip-off"),
        "lead": Effect("field_goal", 6, hue=4, room=2, label="Takes the lead"),
        "run": Effect("touchdown", 12, hue=8, sparkle=True, room=4, label="Big run"),
        "buzzer": Effect("touchdown", 15, hue=10, sparkle=True, room=4, label="Buzzer-beater"),
    }
    opp_length = {"lead": 5, "run": 10, "buzzer": 12}
    after_play = {"lead": 1, "run": 1, "buzzer": 1}   # the wallclock is the shot; it's in a second later
    test_buttons = [("lead", "Takes the lead"), ("run", "Big run"), ("buzzer", "Buzzer-beater"), ("opp_run", "Their run")]

    def classify(self, delta):
        return "lead"

    def detect(self, prev, g, memo):
        if "leader" not in memo:   # first look at this game: nothing is "new" yet
            memo.update(leader=_leader(prev), run={"us": 0, "them": 0}, fired={"us": False, "them": False})
        d = {"us": g["us"] - prev["us"], "them": g["them"] - prev["them"]}
        run, fired = memo["run"], memo["fired"]
        for side, other in (("us", "them"), ("them", "us")):
            if d[side] > 0:
                if d[other] > 0:   # both scored between polls: order unknown, start both runs afresh
                    run[side] = d[side]
                else:
                    run[side] += d[side]
                run[other], fired[other] = 0, False
        lead = _leader(g)
        out = []
        for side in ("us", "them"):
            if d[side] <= 0:
                continue
            p = "" if side == "us" else "opp_"
            if prev["period"] == g["period"] and prev["clock_s"] > 0 and g["clock_s"] <= 0.5 and g["state"] != "pre":
                out.append((side, p + "buzzer", d[side]))
            elif run[side] >= self.RUN and not fired[side]:
                fired[side] = True
                out.append((side, p + "run", run[side]))
            elif lead == side and memo["leader"] not in (side, None):
                out.append((side, p + "lead", d[side]))
        if lead:
            memo["leader"] = lead   # last team that was ahead (a tie doesn't reset it)
        return out

    def is_tap_play(self, p):
        return p.scoring



class WNBA(NBA):
    """Same idea as the NBA (lead changes, runs, buzzer-beaters, not every basket). Nothing here depends on
    quarter length (10 minutes in the WNBA): buzzer-beaters come from the clock hitting zero."""
    id, name, path = "wnba", "WNBA", "basketball/wnba"

def _leader(g):
    return "us" if g["us"] > g["them"] else "them" if g["them"] > g["us"] else None


class MLB(League):
    id, name, sport, path = "mlb", "MLB", "Baseball", "baseball/mlb"
    period_label, periods, has_clock = "Inn ", 9, False
    start_kind = "firstpitch"
    tap_label, tap_help = "Pitch!", "Tap the instant you see the pitcher release a pitch. Do it on 2-3 pitches."
    events = {
        "firstpitch": Effect("kickoff", 10, hue=7, label="First pitch"),
        "run": Effect("field_goal", 6, hue=4, room=2, label="Run"),
        "hr": Effect("kickoff", 10, hue=10, sparkle=True, room=4, label="Home run"),   # the ball flies out, then a burst
        "grandslam": Effect("touchdown", 15, hue=12, sparkle=True, room=4, label="Grand slam"),
    }
    opp_length = {"run": 5, "hr": 8, "grandslam": 12}
    # the wallclock is the pitch: a home run clears the fence ~4 s later, a runner crosses the plate ~5 s later
    after_play = {"run": 5, "hr": 4, "grandslam": 4}
    test_buttons = [("run", "Run"), ("hr", "Home run"), ("grandslam", "Grand slam"), ("opp_hr", "Their home run")]

    def classify(self, delta):
        return "run"

    @staticmethod
    def _homer(text, delta):
        t = (text or "").lower()
        if "homered" in t or "home run" in t or "grand slam" in t:
            return "grandslam" if delta >= 4 or "grand slam" in t else "hr"
        return None

    def detect(self, prev, g, memo):
        out = []
        for side, kind, delta in super().detect(prev, g, memo):
            hr = self._homer(g.get("last_play"), delta)   # the scoreboard's latest play, when ESPN gives it
            out.append((side, ("opp_" if side == "them" else "") + hr if hr else kind, delta))
        return out

    def refine(self, kind, play, delta):
        hr = self._homer(play.text, delta)
        if not hr:
            return kind
        return ("opp_" if kind.startswith("opp_") else "") + hr

    def is_tap_play(self, p):
        return p.text.startswith("Pitch ")


class Soccer(League):
    sport = "Soccer"
    period_label, periods, clock_up = "H", 2, True
    start_kind = "kickoff"
    tap_label = "Kick-off!"
    tap_help = "Tap the instant the ball is kicked at the start of either half."
    events = {
        "goal": Effect("touchdown", 15, hue=10, sparkle=True, room=4, label="Goal"),
        "kickoff": Effect("kickoff", 10, hue=7, label="Kick-off"),
    }
    opp_length = {"goal": 10}
    after_play = {"goal": 0}
    test_buttons = [("goal", "Goal"), ("kickoff", "Kick-off"), ("opp_goal", "Their goal")]

    def __init__(self, code, name, sport="Soccer"):
        super().__init__()
        self.id, self.name, self.path, self.sport = code, name, "soccer/" + code, sport

    def classify(self, delta):
        return "goal"

    def is_tap_play(self, p):
        # key events: only the kick-offs of each half are frequent enough... and unmistakable
        return p.type in ("kickoff", "start-2nd-half") or p.type.startswith("start-extra-time")


SOCCER = [("eng.1", "Premier League"), ("usa.1", "MLS"), ("esp.1", "LaLiga"), ("ger.1", "Bundesliga"),
          ("ita.1", "Serie A"), ("fra.1", "Ligue 1"), ("ned.1", "Eredivisie"), ("por.1", "Primeira Liga"),
          ("sco.1", "Scottish Premiership"), ("bel.1", "Belgian Pro League"), ("tur.1", "Süper Lig"),
          ("eng.2", "Championship"), ("mex.1", "Liga MX"), ("bra.1", "Brasileirão"), ("arg.1", "Liga Profesional (Argentina)"),
          ("uefa.champions", "Champions League"), ("uefa.europa", "Europa League"),
          ("uefa.europa.conf", "Conference League"), ("usa.nwsl", "NWSL")]

# Cups: a team's cup games are separate picks (e.g. "eng.fa:ARS" as well as "eng.1:ARS").
CUPS = [("eng.fa", "FA Cup"), ("eng.league_cup", "Carabao Cup"), ("esp.copa_del_rey", "Copa del Rey"),
        ("ger.dfb_pokal", "DFB-Pokal"), ("usa.open", "U.S. Open Cup")]

# National teams. Men's and women's sides are separate teams ("fifa.world:USA" vs "fifa.wwc:USA"), so pick
# your country in each competition you want.
INTERNATIONAL = [("fifa.world", "World Cup"), ("fifa.wwc", "Women's World Cup"),
                 ("fifa.worldq.concacaf", "World Cup qualifying: Concacaf"),
                 ("fifa.worldq.uefa", "World Cup qualifying: UEFA"),
                 ("fifa.worldq.conmebol", "World Cup qualifying: CONMEBOL"),
                 ("uefa.euro", "Euros"), ("uefa.weuro", "Women's Euros"), ("conmebol.america", "Copa América"),
                 ("concacaf.gold", "Gold Cup"), ("concacaf.w.gold", "W Gold Cup"),
                 ("concacaf.nations.league", "Concacaf Nations League"), ("uefa.nations", "UEFA Nations League"),
                 ("fifa.olympics", "Olympics (men)"), ("fifa.w.olympics", "Olympics (women)"),
                 ("fifa.friendly", "Friendlies (men)"), ("fifa.friendly.w", "Friendlies (women)")]

LEAGUES = {l.id: l for l in [NFL(), NCAAF(), NHL(), NBA(), WNBA(), MLB()] + [Soccer(c, n) for c, n in SOCCER]
           + [Soccer(c, n, "Soccer cups") for c, n in CUPS]
           + [Soccer(c, n, "International soccer") for c, n in INTERNATIONAL]}


def league_of(team_key):
    return LEAGUES.get(team_key.split(":", 1)[0])
