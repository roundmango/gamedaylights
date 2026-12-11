"""Light driver interface.

Two kinds of device:
  PixelDriver  addressable LEDs we stream frames to (Twinkly, WLED, browser preview). Exposes
               n, y[], a[] (each LED's height and angle, 0..1) for the animations in effects.py.
  SceneDriver  lights we send colour commands to (Hue). Gets team colours and named effects.

Both have take_over() / release(): remember how the device was before a game or theme, and put it back
exactly afterwards. What they saved lives in state.json so a restart mid-game still restores properly.
"""
import math


class Driver:
    type = "?"
    kind = "?"
    plays_sound = False   # has play(url): a speaker for the game-day sounds

    def __init__(self, cfg, state):
        self.cfg, self.state = cfg, state
        self.id, self.name = cfg["id"], cfg.get("name") or cfg["type"]
        self.ok, self.error = False, None
        self.active = False   # taken over by us right now

    # saved device state, kept in state.json under saved[device id]
    @property
    def saved(self):
        return self.state["saved"].get(self.id)

    @saved.setter
    def saved(self, v):
        with self.state.lock:
            if v is None:
                self.state["saved"].pop(self.id, None)
            else:
                self.state["saved"][self.id] = v
            self.state.save()

    def start(self):
        """Connect and read what we need (LED count, layout, light list). Sets ok / error."""

    def take_over(self):
        self.active = True

    def release(self):
        self.active = False

    def status(self):
        return {"id": self.id, "type": self.type, "kind": self.kind, "name": self.name,
                "ok": self.ok, "error": self.error, "active": self.active}


def spiral_layout(n, turns=1.0, reverse=False):
    """y = position along the string, a = angle as it winds `turns` times round (a strip: turns = repeats)."""
    y, a = [], []
    for i in range(n):
        p = (n - 1 - i if reverse else i) / max(n - 1, 1)
        y.append(p)
        a.append((p * turns) % 1.0)
    return y, a


class PixelDriver(Driver):
    kind = "pixels"
    has_white = True

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.n, self.y, self.a = 0, [], []
        self.brightness = float(cfg.get("brightness", 1.0))

    def set_layout(self, n, coords=None):
        """coords: [(x, y, z)] from the device's own mapping, else a spiral from the config."""
        self.n = n
        if coords and len(coords) == n:
            ys = [c[1] for c in coords]
            lo, hi = min(ys), max(ys)
            self.y = [(v - lo) / ((hi - lo) or 1) for v in ys]
            self.a = [(math.atan2(c[2], c[0]) / (2 * math.pi)) % 1 for c in coords]
        else:
            lay = self.cfg.get("layout") or {}
            self.y, self.a = spiral_layout(n, float(lay.get("turns", self.default_turns(n))), bool(lay.get("reverse")))

    def default_turns(self, n):
        return max(1.0, n / 30)   # roughly a tree: 30 LEDs per turn

    def frame(self, colors):
        """colors: n (r, g, b, w) tuples, floats allowed."""
        k = self.brightness
        out = []
        for c in colors:
            out.append(tuple(max(0, min(255, int(v * k))) for v in c))
        self.send(out)

    def send(self, colors):
        raise NotImplementedError

    def status(self):
        return dict(super().status(), leds=self.n)


class SceneDriver(Driver):
    kind = "scene"

    def team(self, palette):
        """Show these team colours (while a game is on)."""

    def effect(self, eff, palette, home):
        """Play effect `eff` (effects.Effect) in `palette`, then go back to `home` team colours."""

    def interrupt(self):
        """Stop any running effect (a button was pressed)."""

    def music(self, cols, energy, flash=False):
        """While music plays (the visualizer): slow, smooth changes to these colours (rgb tuples), energy 0..1."""

    def music_end(self):
        """The music stopped: put back anything music() changed."""

    def theme(self, look):
        """Between games: show a theme's look (effects.THEME_HUE entry) without taking the lights over."""
