"""Sports leagues. Each maps score changes to effects and knows how to calibrate the TV delay."""
from ..effects import Effect
from .espn import League


class NFL(League):
    id, name, path = "nfl", "NFL", "football/nfl"
    period_label = "Q"
    start_kind = "kickoff"
    tap_label, tap_help = "Snap!", "Tap the instant you see the ball snapped on TV. Do it on 2-3 plays."
    events = {
        "td": Effect("touchdown", 15, hue=10, sparkle=True, room=4, label="Touchdown"),
        "fg": Effect("field_goal", 6, hue=4, room=2, label="Field goal"),
        "pat": Effect("pulse", 2.5, hue=2, label="Extra point"),
        "two": Effect("pulse", 4, hue=3, room=2, label="Two-point / safety"),
        "kickoff": Effect("kickoff", 10, hue=7, label="Kickoff"),
    }
    opp_length = {"td": 12, "fg": 5, "pat": 2, "two": 3}
    # seconds from the snap until the score is visible on TV (ball crosses the line / kick goes through)
    after_play = {"td": 6, "fg": 4, "pat": 3, "two": 5}
    test_buttons = [("td", "Touchdown"), ("fg", "Field goal"), ("kickoff", "Kickoff"), ("opp_td", "Their touchdown")]

    def classify(self, delta):
        return "td" if delta >= 6 else "fg" if delta == 3 else "two" if delta == 2 else "pat"

    def is_tap_play(self, p):
        return "Timeout" not in p.text and not p.text.startswith("END ")


class NHL(League):
    id, name, path = "nhl", "NHL", "hockey/nhl"
    period_label = "P"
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


LEAGUES = {l.id: l for l in (NFL(), NHL())}


def league_of(team_key):
    return LEAGUES.get(team_key.split(":")[0])
