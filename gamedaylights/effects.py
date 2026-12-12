"""Pixel animations for strings/strips/trees (Twinkly, WLED, the browser preview).

Every pattern is a function of time `s` and each LED's height `y` (0 bottom .. 1 top) and angle `a`
(0..1 round the tree). A strip on a roofline gets y = position along it, so "fill up the tree" becomes
"fill along the strip". Ported unchanged from the original game-day script: the look was tuned on a
real tree (smooth stripes, no black gaps, soft glints), so change with care.
Colours are (r, g, b, w).
"""
import colorsys
import math
import random

from . import colors
from .colors import mix, scale

class Show:
    """Draws frames. Every pattern is a function of time + each LED's height (y) and angle (a)."""

    def __init__(self, layout, palette=None):
        self.t, self.sparkle = layout, [0.0] * layout.n
        self.use(palette or colors.DEFAULT)

    def use(self, p):
        """Switch team colours (ours, or the opponent's for their scores)."""
        self.base, self.accent, self.spark, self.blend = p["base"], p["accent"], p["spark"], p.get("blend", False)

    def team(self, s):
        out = []
        for i in range(self.t.n):
            # two green stripes spiralling slowly up through navy
            ph = (self.t.a[i] * 2 + self.t.y[i] * 1.5 - s * 0.15) % 1
            k = math.cos(ph * 2 * math.pi)
            w = min(1.0, max(0.0, (k - 0.2) / 0.5)); w = w * w * (3 - 2 * w)   # smooth 0..1 across the stripe edge
            if self.blend:     # colours that mix well (gold + gold): glide straight from one to the other
                c = mix(self.base, self.accent, w)
            else:         # colours that don't (blue + red = pink): dim softly through dark instead of blinking
                c = scale(self.base, 1 - 2 * w) if w < 0.5 else scale(self.accent, 2 * w - 1)
            if random.random() < 0.0007:      # ~3 a second across the tree
                self.sparkle[i] = 1.0
            if self.sparkle[i] > 0:           # soft glint: fades up then down over ~1 s, at 60% brightness
                k = 1 - abs(self.sparkle[i] * 2 - 1)
                c = mix(c, scale(self.spark, 0.6), k); self.sparkle[i] -= 0.05
            out.append(c)
        return out

    def touchdown(self, s, length):
        out = []
        for i in range(self.t.n):
            y = self.t.y[i]
            if s < 2.5:      # green fills the tree from the bottom up, fast
                c = self.accent if y < s / 2.0 else scale(self.base, 0.3)
            elif s < length - 3:  # strobe: green/navy flip with a rising white wave
                flip = int(s * 8) % 2
                c = self.accent if (flip ^ (self.t.a[i] > 0.5)) else self.base
                wave = (s * 1.2) % 1
                if abs(y - wave) < 0.06:
                    c = (200, 255, 200, 255)
            else:            # settle back
                p = (s - (length - 3)) / 3
                c = scale(self.accent, 1 - 2 * p) if p < 0.5 else scale(self.base, 2 * p - 1)
            out.append(c)
        return out

    def kickoff(self, s, length):
        """Game on! Ball launched up the tree, a burst of flashes and sparkles, then spinning stripes settle."""
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            if s < 2:                       # the kick: a bright ball climbing to the top, team base below it
                h = s / 2 * 1.05
                c = (0, 0, 0, 255) if abs(y - h) < 0.04 else self.accent if abs(y - h) < 0.1 else scale(self.base, 0.3)
            elif s < 6:                     # burst: whole tree flips accent / base 4x a second, white sparkles
                c = self.accent if int((s - 2) * 4) % 2 == 0 else self.base
                if random.random() < 0.05:
                    c = (0, 0, 0, 255)
            elif s < length - 1.5:          # fast spinning stripes
                ph = (a * 3 + y - s * 1.5) % 1
                c = self.accent if ph < 0.35 else self.base
            else:                           # settle into the base colour
                c = self.base
            out.append(c)
        return out

    def flag(self, s, length):
        """Flag on the play (accent = the flag's colour): it's tossed and drops down the tree, waves gently
        (no strobe), then the team colours come back."""
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            if s < 1.0:                     # the toss: a band of flag colour dropping from the top
                h = 1.05 - s * 1.1
                c = self.accent if abs(y - h) < 0.08 else scale(self.base, 0.35)
            elif s < 1.4:                   # it lands: the whole tree fills
                c = mix(scale(self.base, 0.35), self.accent, (s - 1.0) / 0.4)
            elif s < length - 1.5:          # waving: soft ripples of brightness, never dark
                k = 0.7 + 0.3 * math.sin((y * 2 + a) * 2 * math.pi - s * 4)
                c = scale(self.accent, k)
            else:                           # back to the team colours
                c = mix(self.accent, self.base, (s - (length - 1.5)) / 1.5)
            out.append(c)
        return out

    def field_goal(self, s, length):
        # three green pulses, each shooting up the tree like a kick through the uprights
        p = s % (length / 3)
        return [self.accent if abs(self.t.y[i] - p / (length / 3) * 1.2) < 0.15 else scale(self.base, 0.5)
                for i in range(self.t.n)]

    def pulse(self, s, length):
        k = math.sin(math.pi * s / length)
        return [scale(self.accent, k) for _ in range(self.t.n)]

    def victory(self, s, length):
        out = []
        for i in range(self.t.n):
            h = (self.t.a[i] + self.t.y[i] * 0.5 - s * 0.4) % 1
            c = self.accent if h < 0.33 else self.base if h < 0.66 else self.spark
            if random.random() < 0.01:
                c = (255, 255, 255, 255)
            out.append(c)
        return out

    # ---- Christmas themes (r, g, b, w). Each is a function of time + LED position ----
    def x_candy(self, s, length):        # candy cane: red and white stripes spiralling up
        return [(255, 0, 0, 0) if ((self.t.a[i] + self.t.y[i] * 2 - s * 0.3) % 0.5) < 0.25 else (0, 0, 0, 180)
                for i in range(self.t.n)]

    def x_warm(self, s, length):         # classic warm white, each bulb twinkling gently on its own
        return [(40, 12, 0, int(140 + 100 * math.sin(s * (1.5 + (i * 7919 % 13) / 10) + i))) for i in range(self.t.n)]

    def x_vintage(self, s, length):      # old-fashioned big bulbs: red, green, blue, orange, gold, each fixed
        pal = [(255, 0, 0, 0), (0, 200, 0, 0), (0, 40, 255, 0), (255, 70, 0, 0), (255, 140, 0, 40)]
        out = []
        for i in range(self.t.n):
            c = pal[(i * 31) % len(pal)]
            k = 0.75 + 0.25 * math.sin(s * 2 + i * 1.7)
            out.append(scale(c, k))
        return out

    def x_snow(self, s, length):         # snowfall: flakes drifting down through midnight blue
        out = []
        for i in range(self.t.n):
            col = int(self.t.a[i] * 24)               # 24 columns round the tree, each with its own flake
            fall = (s * (0.12 + (col * 37 % 10) / 80) + col * 0.37) % 1.2
            c = (0, 4, 30, 0)
            if abs(self.t.y[i] - (1.1 - fall)) < 0.04:
                c = (20, 20, 30, 230)
            out.append(c)
        return out

    def x_garland(self, s, length):      # green tree, gold garland winding up, red ornaments, warm star on top
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            if y > 0.93:
                c = scale((255, 120, 0, 200), 0.8 + 0.2 * math.sin(s * 3))
            elif abs(((a + y * 3) % 1) - (s * 0.05 % 1)) < 0.05 or abs(((a + y * 3) % 1) - ((s * 0.05 + 0.5) % 1)) < 0.05:
                c = (255, 110, 0, 30)
            elif i % 11 == 0:
                c = (255, 0, 0, 0)
            else:
                c = (0, 110, 10, 0)
            out.append(c)
        return out

    def x_aurora(self, s, length):       # northern lights: slow green / teal / violet waves
        out = []
        for i in range(self.t.n):
            v = math.sin(self.t.y[i] * 6 + s * 0.8 + math.sin(self.t.a[i] * 6.28 + s * 0.3) * 2)
            u = math.sin(self.t.a[i] * 12.6 - s * 0.5)
            out.append((int(max(0, u) * 120), int(140 + 100 * v), int(90 + 90 * u), 0))
        return out

    def x_rainbow(self, s, length):      # festive rainbow sweeping up the tree
        out = []
        for i in range(self.t.n):
            h = (self.t.y[i] * 0.8 + self.t.a[i] * 0.2 - s * 0.25) % 1
            r, g, b = (max(0, math.cos((h - o) * 2 * math.pi)) for o in (0, 1 / 3, 2 / 3))
            out.append((int(255 * r), int(255 * g), int(255 * b), 0))
        return out

    def x_fire(self, s, length):         # yule log: flames licking up from the bottom
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            h = 0.55 + 0.25 * math.sin(a * 18 + s * 5) * math.sin(a * 7 - s * 3.3) + 0.1 * random.random()
            k = max(0.0, 1 - y / max(h, 0.05))
            out.append((int(255 * min(1, k * 1.4)), int(130 * k * k), 0, int(40 * k ** 3)))
        return out

    def x_icicles(self, s, length):      # icicles: cold white drips sliding down from the top
        out = []
        for i in range(self.t.n):
            col = int(self.t.a[i] * 30)
            drop = 1 - ((s * 0.35 + col * 0.61) % 1.4)
            d = self.t.y[i] - drop
            c = (0, 20, 60, 10)
            if 0 <= d < 0.12:
                k = 1 - d / 0.12
                c = (int(60 * k), int(120 * k), int(255 * k), int(200 * k))
            out.append(c)
        return out

    def x_ornaments(self, s, length):    # bulbs popping on in random colours and fading, all over
        if not hasattr(self, "orn"):
            self.orn = [(0.0, (0, 0, 0, 0))] * self.t.n
        pal = [(255, 0, 0, 0), (0, 220, 0, 0), (0, 40, 255, 0), (255, 120, 0, 0), (180, 0, 255, 0), (0, 0, 0, 255)]
        out = []
        for i in range(self.t.n):
            t0, c = self.orn[i]
            if s - t0 > 1.6 or t0 > s:
                if random.random() < 0.02:
                    self.orn[i] = (s, random.choice(pal)); t0, c = self.orn[i]
            k = max(0.0, 1 - (s - t0) / 1.6) if 0 <= s - t0 else 0
            out.append(scale(c, k))
        return out

    def x_sleigh(self, s, length):       # Santa's sleigh: a gold comet circling up the tree, glitter trail behind
        out = []
        head = (s * 0.09) % 1.0           # height of the sleigh
        ang = (s * 0.5) % 1.0             # angle round the tree
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            back = (ang - a) % 1.0        # how far behind the sleigh (in turns)
            dy = abs(y - (head - back * 0.09 / 0.5))
            c = (0, 3, 15, 0)
            if dy < 0.08 and back < 0.85:
                k = 1 - back / 0.85
                c = (int(255 * k), int(150 * k), 0, int(220 * k if back < 0.05 else 60 * k * random.random()))
            out.append(c)
        return out

    def x_present(self, s, length):      # wrapped present: green paper, red ribbon round and over, sparkles
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            ribbon = abs(y - 0.5) < 0.06 or min(abs(a - 0.25), abs(a - 0.75)) < 0.04
            c = (255, 0, 0, 0) if ribbon else (0, 140, 20, 0)
            if random.random() < 0.004:
                c = (255, 170, 0, 255)
            out.append(c)
        return out

    def x_starburst(self, s, length):    # light pours down from the star in waves of gold and white
        out = []
        for i in range(self.t.n):
            y = self.t.y[i]
            if y > 0.93:
                out.append((255, 150, 0, 255)); continue
            w = ((1 - y) - s * 0.45) % 0.5
            k = max(0.0, 1 - w / 0.15)
            out.append((int(255 * k), int(120 * k), 0, int(160 * k * k)))
        return out

    def x_frost(self, s, length):        # frost: icy blue with shimmering white glints
        out = []
        for i in range(self.t.n):
            k = 0.6 + 0.4 * math.sin(s * 0.7 + self.t.y[i] * 4 + self.t.a[i] * 6.28)
            c = (0, int(60 * k), int(200 * k), int(30 * k))
            if random.random() < 0.02:
                c = (80, 120, 255, 255)
            out.append(c)
        return out

    def x_fireworks(self, s, length):    # New Year's: bursts blooming in random spots round the tree
        if not hasattr(self, "fw") or s < 0.06:
            self.fw = []
        if random.random() < 0.15:
            self.fw.append((s, random.random(), 0.2 + random.random() * 0.75,
                            random.choice([(255, 0, 0, 0), (0, 255, 0, 0), (0, 60, 255, 0), (255, 150, 0, 0),
                                           (200, 0, 255, 0), (0, 0, 0, 255)])))
        self.fw = [f for f in self.fw if s - f[0] < 1.5]
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            c = (0, 0, 0, 0)
            for t0, fa, fy, col in self.fw:
                r = (s - t0) * 0.25
                da = min(abs(a - fa), 1 - abs(a - fa)) * 2.2
                d = math.hypot(da, y - fy)
                if abs(d - r) < 0.06:
                    c = scale(col, 1 - (s - t0) / 1.5)
            out.append(c)
        return out

    def x_gingerbread(self, s, length):  # gingerbread house: warm brown-orange with white icing zigzags
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            zig = abs(((a * 16) % 2) - 1) * 0.05           # zigzag icing lines every so often up the tree
            icing = any(abs(y - (b + zig)) < 0.022 for b in (0.18, 0.42, 0.66, 0.88))
            c = (0, 0, 0, 230) if icing else (200, 55, 0, 0)
            if not icing and i % 17 == 0:                    # gumdrops
                c = [(255, 0, 0, 0), (0, 200, 0, 0), (255, 140, 0, 0)][(i // 17) % 3]
            out.append(c)
        return out

    def x_rudolph(self, s, length):      # Rudolph: a glowing red nose dashing round a dim, starry tree
        out = []
        ang, hy = (s * 0.35) % 1, 0.5 + 0.35 * math.sin(s * 0.6)
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            d = math.hypot(min(abs(a - ang), 1 - abs(a - ang)) * 2.2, y - hy)
            c = (0, 2, 12, 0)
            if random.random() < 0.01:
                c = (0, 0, 0, 120)
            if d < 0.22:
                k = (1 - d / 0.22) ** 0.7 * (0.7 + 0.3 * math.sin(s * 9))
                c = (int(255 * k), 0, 0, 0)
            out.append(c)
        return out

    def x_snowglobe(self, s, length):    # snow globe: shaken, the snow swirls up, then slowly settles
        out = []
        phase = s % 10                                     # shake every 10 s
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            seed = (i * 7919) % 1000 / 1000
            if phase < 2.5:                                # swirling up
                h = (seed + phase * 0.5 + a * 0.3) % 1
            else:                                          # settling down
                h = max(0.0, seed - (phase - 2.5) * 0.12 * (0.5 + seed))
            c = (0, 10, 60, 0)
            if abs(y - h) < 0.06 and (i % 2 == 0):
                c = (30, 30, 50, 220)
            out.append(c)
        return out

    def x_tinsel(self, s, length):       # tinsel: silver and gold glitter shimmering fast
        out = []
        for i in range(self.t.n):
            k = random.random() ** 3
            gold = (i // 5) % 2
            out.append((int(255 * k), int(140 * k), 0, int(60 * k)) if gold else (int(40 * k), int(60 * k), int(90 * k), int(255 * k)))
        return out

    def x_holly(self, s, length):        # holly: deep green with clusters of red berries glowing in turn
        out = []
        for i in range(self.t.n):
            if i % 9 in (0, 1):
                k = 0.4 + 0.6 * max(0, math.sin(s * 1.5 - i * 0.05))
                out.append((int(255 * k), 0, 0, 0))
            else:
                out.append((0, 70 + int(30 * math.sin(s + self.t.y[i] * 3)), 5, 0))
        return out

    def x_chase(self, s, length):        # old theatre marquee: red, green, white chasing along the string
        pal = [(255, 0, 0, 0), (0, 220, 0, 0), (0, 0, 0, 255)]
        step = int(s * 6)
        return [pal[(i + step) % 3] if (i + step) % 6 < 3 else scale(pal[(i + step) % 3], 0.15) for i in range(self.t.n)]

    def x_bubbles(self, s, length):      # 1950s bubble lights: coloured bubbles rising up
        out = []
        pal = [(255, 0, 0, 0), (0, 220, 0, 0), (0, 60, 255, 0), (255, 140, 0, 0), (200, 0, 255, 0)]
        for i in range(self.t.n):
            col = int(self.t.a[i] * 20)
            c = scale(pal[col % 5], 0.12)
            for b in range(3):
                h = (s * (0.15 + (col % 4) * 0.03) + b / 3 + col * 0.17) % 1
                if abs(self.t.y[i] - h) < 0.035:
                    c = pal[col % 5]
            out.append(c)
        return out

    def x_silentnight(self, s, length):  # silent night: deep blue, slow warm candle-glows coming and going
        out = []
        for i in range(self.t.n):
            k = max(0.0, math.sin(s * (0.3 + (i * 13 % 7) / 20) + i * 2.1)) ** 6
            out.append((int(10 + 200 * k), int(60 * k), int(40 * (1 - k)), int(120 * k)))
        return out

    def x_spotlight(self, s, length):    # searchlight: a gold beam sweeping round a green tree
        out = []
        beam = (s * 0.3) % 1
        for i in range(self.t.n):
            d = min(abs(self.t.a[i] - beam), 1 - abs(self.t.a[i] - beam))
            k = max(0.0, 1 - d / 0.12)
            base = (0, 50, 5, 0)
            out.append(tuple(int(b + (g - b) * k) for b, g in zip(base, (255, 150, 0, 200))))
        return out

    # ---- a look made from a palette (Plex: the colours of the poster of what you're watching) ----
    poster_look = None   # {"slots": colours round the tree, "period": seconds for the colours to go round once}

    def poster(self, s, length):
        """The palette blended smoothly round and up the tree, drifting slowly (once round every `period`
        seconds, 20-60) with a soft brightness swell that rolls up the tree just as slowly. Neighbouring bulbs
        always show nearly the same colour and nothing changes quickly: no flicker, no twinkle, no black."""
        look = self.poster_look or {}
        cols = look.get("slots") or [(255, 190, 120, 0)]
        period = max(20.0, min(60.0, float(look.get("period") or 40)))
        d, w = s / period, s / (period * 1.5)
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            k = 0.88 + 0.12 * math.sin(2 * math.pi * (y * 0.5 - w))
            c = _along(cols, a + y * 0.6 - d)   # (a whole loop round the tree: no seam where a wraps)
            m = max(max(c), 1)   # blends keep full brightness (red into green passes yellow, not brown)
            out.append(scale(c, k * 255 / m))
        return out

    def intermission(self, s, length):
        """Plex, paused: the poster colours as a soft ribbon winding up the tree (candy-cane style, but the
        edges blend: no hard stripes), one turn rising about every 8 s, over a dim wash of the colours, with a
        warm glow at the top. Nothing flickers and nothing goes black."""
        look = self.poster_look or {}
        cols = look.get("slots") or [(255, 190, 120, 0)]
        warm = (255, 150, 60, 90)
        out = []
        for i in range(self.t.n):
            y, a = self.t.y[i], self.t.a[i]
            w = 0.5 + 0.5 * math.cos(2 * math.pi * (a + y * 1.5 - s / 8))   # 1.5 turns of ribbon up the tree
            w = w * w * (3 - 2 * w)
            rib = _along(cols, y * 0.5 - s / 40)                            # the ribbon slowly changes colour
            m = max(max(rib), 1)
            rib = scale(rib, 255 / m)
            bg = _along(cols, y * 0.5 - s / 40 + 0.5)
            bg = scale(bg, 0.22 * 255 / max(max(bg), 1))
            c = mix(bg, rib, w)
            g = max(0.0, min(1.0, (y - 0.78) / 0.22))                       # the warm glow at the top
            out.append(mix(c, warm, 0.85 * g * g * (3 - 2 * g)))
        return out

    def fade(self, s, length):
        k = max(0.0, 1 - s / length)
        return [scale(self.base, k) for _ in range(self.t.n)]

    def goal(self, s, length):
        """Hockey goal: the red goal lamp spins round the tree, then a touchdown-style burst in team colours."""
        if s >= 3:
            return self.touchdown(s - 3 + 2.5, length - 0.5)   # skip the fill: straight into the strobe
        out = []
        beam = (s * 1.6) % 1
        for i in range(self.t.n):
            d = min(abs(self.t.a[i] - beam), 1 - abs(self.t.a[i] - beam))
            k = max(0.0, 1 - d / 0.18)
            out.append(mix(scale(self.base, 0.25), (255, 0, 0, 0), k))
        return out


THEMES = {"x_candy": "Candy cane", "x_warm": "Warm white", "x_vintage": "Vintage bulbs", "x_snow": "Snowfall",
          "x_garland": "Garland & star", "x_aurora": "Northern lights", "x_rainbow": "Rainbow", "x_fire": "Yule log",
          "x_icicles": "Icicles", "x_ornaments": "Ornaments", "x_sleigh": "Santa's sleigh", "x_present": "Wrapped present",
          "x_starburst": "Starburst", "x_frost": "Frost", "x_fireworks": "Fireworks", "x_gingerbread": "Gingerbread",
          "x_rudolph": "Rudolph", "x_snowglobe": "Snow globe", "x_tinsel": "Tinsel", "x_holly": "Holly",
          "x_chase": "Theatre marquee", "x_bubbles": "Bubble lights", "x_silentnight": "Silent night",
          "x_spotlight": "Searchlight"}
# The same themes on Hue lights (team-colour lights, when "Hue lights match the theme" is on): five colours
# along a gradient light (single-colour bulbs take one each, in turn), a gradient mode, and a Hue effect.
W, WW, ICE, GOLD, RED, GRN = (255, 255, 255), (255, 170, 80), (150, 200, 255), (255, 180, 40), (255, 0, 0), (0, 160, 40)
THEME_HUE = {
    "x_candy": ([RED, W, RED, W, RED], "random_pixelated", None),
    "x_warm": ([WW] * 5, "interpolated_palette", "candle"),
    "x_vintage": ([RED, GRN, (0, 60, 255), (255, 110, 0), GOLD], "random_pixelated", None),
    "x_snow": ([(10, 20, 90), W, (10, 20, 90), W, (10, 20, 90)], "random_pixelated", "glisten"),
    "x_garland": ([GRN, GOLD, GRN, RED, GOLD], "random_pixelated", "sparkle"),
    "x_aurora": ([(0, 255, 90), (0, 200, 180), (120, 0, 255), (0, 200, 180), (0, 255, 90)], "interpolated_palette", None),
    "x_rainbow": ([RED, (255, 140, 0), (0, 200, 0), (0, 80, 255), (160, 0, 255)], "interpolated_palette", "prism"),
    "x_fire": ([(255, 60, 0), (255, 120, 0), (255, 30, 0), (255, 140, 10), (255, 60, 0)], "interpolated_palette", "fire"),
    "x_icicles": ([ICE, W, ICE, W, ICE], "interpolated_palette", "glisten"),
    "x_ornaments": ([RED, GOLD, (0, 80, 255), GRN, (200, 0, 200)], "random_pixelated", "sparkle"),
    "x_sleigh": ([GOLD, RED, GOLD, (40, 20, 0), GOLD], "interpolated_palette", "sparkle"),
    "x_present": ([GRN, RED, GRN, RED, GRN], "random_pixelated", None),
    "x_starburst": ([GOLD, W, GOLD, W, GOLD], "interpolated_palette", "glisten"),
    "x_frost": ([ICE, (60, 120, 255), W, (60, 120, 255), ICE], "interpolated_palette", "glisten"),
    "x_fireworks": ([RED, (0, 80, 255), GOLD, GRN, (200, 0, 255)], "random_pixelated", "sparkle"),
    "x_gingerbread": ([(200, 80, 10), W, (200, 80, 10), W, (200, 80, 10)], "random_pixelated", None),
    "x_rudolph": ([(10, 10, 60), RED, (10, 10, 60), (10, 10, 60), (10, 10, 60)], "interpolated_palette", "sparkle"),
    "x_snowglobe": ([(30, 60, 200), W, (30, 60, 200), W, (30, 60, 200)], "random_pixelated", "glisten"),
    "x_tinsel": ([(200, 200, 220), GOLD, (200, 200, 220), GOLD, (200, 200, 220)], "random_pixelated", "sparkle"),
    "x_holly": ([GRN, RED, GRN, GRN, RED], "random_pixelated", None),
    "x_chase": ([RED, GRN, W, RED, GRN], "random_pixelated", "sparkle"),
    "x_bubbles": ([RED, (0, 80, 255), GRN, GOLD, (200, 0, 200)], "random_pixelated", None),
    "x_silentnight": ([(10, 20, 120), WW, (10, 20, 120), (10, 20, 120), WW], "interpolated_palette", None),
    "x_spotlight": ([GRN, GOLD, GRN, GRN, GRN], "interpolated_palette", None),
}
THEME_LENGTH = 15   # only matters for the demo loop; themes run until changed


BANDS = 8
# bass .. treble: red, orange, yellow, green, teal, blue, violet, magenta
BAND_COLOURS = [(255, 0, 0, 0), (255, 90, 0, 0), (255, 200, 0, 0), (40, 255, 0, 0), (0, 255, 150, 0),
                (0, 90, 255, 0), (120, 0, 255, 0), (255, 0, 160, 0)]


class Bars:
    """Band levels from the music, smoothed so nothing flickers: level rises quickly (60 ms) and falls back
    gently (350 ms); slow is a calmer version (0.5 s) for the smooth styles; energy is slow's average.
    Each band also has a peak that hangs a moment then drops."""

    def __init__(self):
        self.level, self.peak, self.hold = [0.0] * BANDS, [0.0] * BANDS, [0.0] * BANDS
        self.slow, self.energy = [0.0] * BANDS, 0.0

    def step(self, bands, dt):
        up, down, calm = 1 - math.exp(-dt / 0.06), 1 - math.exp(-dt / 0.35), 1 - math.exp(-dt / 0.5)
        for b in range(BANDS):
            v = max(0.0, min(1.0, bands[b] if b < len(bands) else 0.0))
            lv = self.level[b]
            self.level[b] = lv + (v - lv) * (up if v > lv else down)
            self.slow[b] += (v - self.slow[b]) * calm
            if self.level[b] >= self.peak[b]:
                self.peak[b], self.hold[b] = self.level[b], 0.35
            elif self.hold[b] > 0:
                self.hold[b] -= dt
            else:
                self.peak[b] = max(self.level[b], self.peak[b] - dt * 0.6)
        self.energy = sum(self.slow) / BANDS


def swell(since_beat):
    """A beat's soft swell: up in 80 ms, back down over about half a second. 0..1."""
    t = since_beat
    return t / 0.08 if t < 0.08 else math.exp(-(t - 0.08) / 0.5)


def _along(cols, p):
    """A colour at position p (wraps at 1) along a smooth loop through cols."""
    p = (p % 1) * len(cols)
    k = p % 1
    k = k * k * (3 - 2 * k)
    return mix(cols[int(p) % len(cols)], cols[(int(p) + 1) % len(cols)], k)


def v_glow(layout, bars, since_beat, now, st, base):
    """Calm and smooth: the colours drift slowly round and up the tree, the whole tree breathing with the
    music: the bottom with the bass, the top with the highs, and a soft swell on each beat."""
    dt = min(0.1, now - st.get("gl_at", now))
    st["gl_at"] = now
    st["gl"] = (st.get("gl", 0.0) + dt * (0.015 + 0.06 * bars.energy)) % 1
    cols = st["cols"][::2] if st.get("album") else st["cols"]
    bass, high = sum(bars.slow[:2]) / 2, sum(bars.slow[4:]) / 4
    sw = swell(since_beat) if since_beat < 2 else 0.0
    out = []
    for y, a in zip(layout.y, layout.a):
        c = _along(cols, a * 0.5 + y * 0.35 + st["gl"])
        g = min(1.0, 0.3 + 0.45 * (bass + (high - bass) * y) + 0.25 * sw * (1 - 0.4 * y))
        out.append(tuple(x * g for x in c))
    return out


def v_waves(layout, bars, since_beat, now, st, base):
    """Soft waves of colour flowing up the tree, faster when the music is busier; each beat sends a wide,
    gentle wave of light up through them."""
    dt = min(0.1, now - st.get("wv_at", now))
    st["wv_at"] = now
    st["wv"] = (st.get("wv", 0.0) + dt * (0.06 + 0.3 * bars.energy)) % 1
    waves = st.setdefault("waves", [])
    beat_at = round(now - since_beat, 2)
    if since_beat < 0.3 and abs(beat_at - st.get("wv_beat", 0)) > 0.05:
        st["wv_beat"] = beat_at
        waves.append(beat_at)
    waves[:] = [w for w in waves if now - w < 2.6]
    cols = st["cols"][::2] if st.get("album") else st["cols"]
    g0 = 0.3 + 0.35 * bars.energy
    out = []
    for y, a in zip(layout.y, layout.a):
        c = _along(cols, y * 0.8 - st["wv"] + a * 0.15)
        lift = 0.0
        for w in waves:
            age = now - w
            h = age * 0.5 - 0.2
            lift += math.exp(-((y - h) / 0.16) ** 2) * (1 - age / 2.6) * 0.55
        g = min(1.0, g0 + lift)
        out.append(tuple(x * g for x in c))
    return out


def v_spectrum(layout, bars, since_beat, now, st, base):
    """A spectrum analyser on the LEDs: bass to treble round the tree (mirrored, so every side shows the
    whole range), each band a bar of its colour rising from the bottom with a white peak dot above it.
    Above the bars a dim glow of the band colour (never black); each beat lifts that glow briefly."""
    glow = 0.06 + 0.14 * (swell(since_beat) if since_beat < 2 else 0.0)
    out = []
    for i in range(len(layout.y)):
        y, a = layout.y[i], layout.a[i]
        u = (a * 2) % 1
        b = min(BANDS - 1, int((1 - abs(2 * u - 1)) * BANDS))
        c = st["cols"][b]
        h, pk = bars.level[b], bars.peak[b]
        edge = max(0.0, min(1.0, (h - y) / 0.15 + 0.5))   # a soft top to the bar
        g = glow + (1 - glow) * edge
        dot = max(0.0, 1 - abs(y - pk - 0.04) / 0.08) if pk > 0.04 else 0.0
        out.append((c[0] * g, c[1] * g, c[2] * g, 90 * dot))
    return out


def _hue(h, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1, 1, 1)
    return (255 * r * v, 255 * g * v, 255 * b * v, 0)


def _loudest(bars):
    return max(range(BANDS), key=lambda b: bars.level[b])


def v_meter(layout, bars, since_beat, now, st, base):
    """A level meter: the whole tree fills from the bottom with the music, green to yellow to red, peak line on top."""
    lv = sum(bars.level) / BANDS
    pk = sum(bars.peak) / BANDS
    out = []
    for y in layout.y:
        c = (40, 255, 0) if y < 0.55 else (255, 200, 0) if y < 0.8 else (255, 0, 0)
        g = 0.05 + 0.95 * max(0.0, min(1.0, (lv * 1.15 - y) / 0.05 + 0.5))
        dot = max(0.0, 1 - abs(y - pk * 1.15 - 0.02) / 0.03) if pk > 0.04 else 0.0
        out.append((c[0] * g, c[1] * g, c[2] * g, 220 * dot))
    return out


def v_rings(layout, bars, since_beat, now, st, base):
    """Each beat sends a ring of light up the tree in the colour of the loudest band; a dim glow in between."""
    rings = st.setdefault("rings", [])
    beat_at = round(now - since_beat, 2)   # a new beat (however many frames ago it landed)
    if since_beat < 0.3 and abs(beat_at - st.get("ring_beat", 0)) > 0.05:
        st["ring_beat"] = beat_at
        rings.append((beat_at, st["cols"][_loudest(bars)]))
    rings[:] = [r for r in rings if now - r[0] < 1.6]
    bg = scale(st["cols"][max(range(BANDS), key=lambda b: bars.slow[b])], 0.08 + 0.15 * bars.energy)
    out = []
    for y in layout.y:
        c = list(bg)
        for t0, col in rings:
            h = (now - t0) * 0.7 - 0.12
            k = math.exp(-((y - h) / 0.12) ** 2) * (1 - (now - t0) / 1.6)
            for n in range(4):
                c[n] = min(255.0, c[n] + col[n] * k)
        out.append(tuple(c))
    return out


def v_sparkle(layout, bars, since_beat, now, st, base):
    """Glitter: the highs set off sparkles in the band colours, the bass sets the glow under them."""
    n = len(layout.y)
    lv = st.get("sp")
    if lv is None or len(lv) != n:
        lv = st["sp"] = [[0.0, (0, 0, 0, 0)] for _ in range(n)]
    dt = min(0.1, now - st.get("sp_at", now))
    st["sp_at"] = now
    treble = sum(bars.level[4:]) / 4
    rate = n * dt * (0.3 + 5 * treble ** 1.5)   # new sparkles this frame
    for _ in range(int(rate) + (1 if random.random() < rate % 1 else 0)):
        k = random.randrange(n)
        lv[k] = [1.0, st["cols"][random.randrange(BANDS)]]
    bass = sum(bars.level[:2]) / 2
    glow = scale(st["cols"][0], 0.04 + 0.25 * bass ** 2)
    out = []
    for k in range(n):
        v, c = lv[k]
        lv[k][0] = v * math.exp(-dt / 0.25)
        out.append(tuple(max(g, x * v) for g, x in zip(glow, c)))
    return out


def v_rainbow(layout, bars, since_beat, now, st, base):
    """A rainbow swirling round the tree, faster with louder music, brighter with the bass and on each beat."""
    dt = min(0.1, now - st.get("rb_at", now))
    st["rb_at"] = now
    loud = sum(bars.level) / BANDS
    st["ph"] = (st.get("ph", 0.0) + dt * (0.05 + 0.6 * loud)) % 1
    kick = math.exp(-since_beat / 0.2) if since_beat < 1 else 0.0
    v = min(1.0, 0.2 + 0.6 * sum(bars.level[:2]) / 2 + 0.3 * kick)
    if st.get("album"):   # swirl through the album's colours instead of the rainbow
        cols = st["cols"]
        out = []
        for y, a in zip(layout.y, layout.a):
            p = ((a + y * 0.5 + st["ph"]) % 1) * BANDS
            c = mix(cols[int(p) % BANDS], cols[(int(p) + 1) % BANDS], p % 1)
            out.append(tuple(x * v for x in c))
        return out
    return [_hue(a + y * 0.5 + st["ph"], v) for y, a in zip(layout.y, layout.a)]


def v_theme(layout, bars, since_beat, now, st, base):
    """Your look, dancing: the theme you picked, its brightness following the music and swelling on each beat."""
    t = since_beat
    swell = t / 0.05 if t < 0.05 else math.exp(-(t - 0.05) / 0.3)
    loud = sum(bars.level) / BANDS
    g = min(1.0, 0.25 + 0.5 * loud + 0.35 * swell)
    return [tuple(v * g for v in (tuple(c) + (0,))[:4]) for c in base]


VISUALIZERS = {"glow": ("Glow (smooth)", v_glow), "waves": ("Colour waves (smooth)", v_waves),
               "spectrum": ("Spectrum", v_spectrum), "meter": ("Level meter", v_meter), "rings": ("Beat rings", v_rings),
               "sparkle": ("Glitter", v_sparkle), "rainbow": ("Rainbow swirl", v_rainbow), "theme": ("Your look, dancing", v_theme)}


def band_colours(cols):
    """BANDS colours spread along a few (an album's): bass gets the first, treble the last, blends between."""
    if not cols:
        return BAND_COLOURS
    out = []
    for b in range(BANDS):
        p = b * (len(cols) - 1) / (BANDS - 1)
        c = mix(cols[int(p)], cols[min(len(cols) - 1, int(p) + 1)], p % 1)
        out.append(tuple(c[:3]) + (0,))
    return out


def visualizer(layout, bars, since_beat, style="glow", now=0.0, st=None, base=None, cols=None):
    """cols: colours to use (an album cover's) instead of the spectrum's red-to-magenta."""
    fn = VISUALIZERS.get(style, VISUALIZERS["glow"])[1]
    st = st if st is not None else {}
    st["cols"], st["album"] = band_colours(cols), bool(cols)
    return fn(layout, bars, since_beat, now, st, base or [(0, 0, 0, 0)] * len(layout.y))


class Effect:
    """One named event effect.
    pixels: Show method name; length: seconds; hue: how many times Hue team lights flash accent/base;
    sparkle: Hue sparkle afterwards; room: flashes on 'flash on scores' lights (0 = not a score)."""

    def __init__(self, pixels, length, hue=3, sparkle=False, room=0, label="", color=None):
        self.pixels, self.length, self.hue, self.sparkle, self.room, self.label = pixels, length, hue, sparkle, room, label
        self.color = color   # fixed colour instead of the team's: ((r, g, b, w) for LEDs, (r, g, b) for bulbs)

    def palette(self, pal):
        """The colours to play it in: the team's, or the team's with this effect's own colour as the accent."""
        if not self.color:
            return pal
        return dict(pal, accent=self.color[0], blend=False, hue=(pal["hue"][0], self.color[1]))


YELLOW_FLAG = ((255, 150, 0, 0), (255, 190, 0))
RED_FLAG = ((255, 0, 0, 0), (255, 0, 0))


COMMON = {
    "win": Effect("victory", 120, hue=12, sparkle=True, label="Win"),
    "win_short": Effect("victory", 10, hue=6, sparkle=True, label="Win"),
    "loss": Effect("fade", 8, hue=0, label="Loss"),
}
