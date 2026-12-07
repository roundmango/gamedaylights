"""Team colours.

A palette has LED colours as (r, g, b, w) tuples (w = white channel, folded into RGB on RGB-only
strips) and plain sRGB colours for Hue:
  base    the main colour (stripes run through it)
  accent  stripes and score flashes
  spark   soft glints during the game
  blend   True if base and accent mix nicely (gold + gold); False fades through dark instead,
          so e.g. blue + red never turns pink
  hue     (base, accent) sRGB for Hue lights
Most come from ESPN's team colours, lifted to full brightness. A few are tuned by hand.
"""
import colorsys
import math

# Hand-tuned on real LEDs. Keyed "league:ABBR".
TUNED = {
    "nfl:SEA": {"base": (0, 30, 140, 0), "accent": (50, 255, 0, 0), "spark": (40, 45, 50, 60),
                "hue": ((0, 40, 255), (105, 200, 30))},
    "nfl:BUF": {"base": (0, 40, 200, 0), "accent": (255, 0, 0, 0), "spark": (0, 0, 0, 200),
                "hue": ((0, 50, 230), (230, 0, 20))},
    "nfl:HOU": {"base": (0, 20, 120, 0), "accent": (255, 0, 10, 0), "spark": (0, 0, 0, 200),
                "hue": ((0, 30, 160), (200, 10, 30))},
    "nfl:PIT": {"base": (180, 70, 0, 0), "accent": (255, 150, 0, 40), "spark": (0, 0, 0, 200), "blend": True,
                "hue": ((255, 170, 0), (255, 240, 200))},
}

# teams we know nothing about yet: soft white with blue
DEFAULT = {"base": (0, 0, 0, 120), "accent": (0, 40, 255, 0), "spark": (0, 0, 0, 200), "blend": False,
           "hue": ((255, 210, 160), (0, 40, 255))}

_learned = {}


def hex_rgb(h):
    h = (h or "").lstrip("#")
    if len(h) != 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def lift(c, top):
    """Scale so the brightest channel is `top` (LEDs need it bright; dark navy reads as black)."""
    m = max(c) or 1
    return tuple(int(v * top / m) for v in c)


def _is_greyish(c):
    return max(c) - min(c) < 40


def _blends(a, b):
    """Colours whose mixture still looks like the team (close hues)."""
    if _is_greyish(a) or _is_greyish(b):
        return False
    ha = colorsys.rgb_to_hsv(*[v / 255 for v in a])[0]
    hb = colorsys.rgb_to_hsv(*[v / 255 for v in b])[0]
    d = abs(ha - hb)
    return min(d, 1 - d) < 1 / 8


def learn(key, color_hex, alt_hex):
    """Remember ESPN's colours for a team (hand-tuned ones win)."""
    if key in TUNED:
        return
    b, a = hex_rgb(color_hex), hex_rgb(alt_hex)
    if not b:
        return
    if max(b) < 30 and a and max(a) >= 60:   # black base (black-and-gold teams): the colour becomes the base
        b, a = a, None
    if not a or (_is_greyish(a) and max(a) < 60) or a == b:   # black / missing alternate: use white
        a = (255, 255, 255)
    if max(b) < 30:
        b = (200, 200, 200)
    accent = lift(a, 255)
    if _is_greyish(accent) and max(accent) > 200:   # white accent: use the white channel
        accent_rgbw = (0, 0, 0, 220)
    else:
        accent_rgbw = accent + (0,)
    _learned[key] = {"base": lift(b, 160) + (0,), "accent": accent_rgbw, "spark": (0, 0, 0, 200),
                     "blend": _blends(b, a), "hue": (lift(b, 255), lift(a, 255))}


def palette(key):
    p = dict(DEFAULT)
    p.update(_learned.get(key, {}))
    p.update(TUNED.get(key, {}))
    return p


# ---- colour maths ----
def mix(c1, c2, t):
    return tuple(a + (b - a) * t for a, b in zip(c1, c2))


def scale(c, k):
    return tuple(v * k for v in c)


def rgbw_to_rgb(c):
    """Fold the white channel into RGB for strips without a white LED."""
    r, g, b, w = c
    return (min(255, r + w), min(255, g + w), min(255, b + w))


def srgb_to_xy(rgb):
    """sRGB 0-255 to CIE xy (what Hue wants)."""
    lin = [((v / 255 + 0.055) / 1.055) ** 2.4 if v / 255 > 0.04045 else v / 255 / 12.92 for v in rgb]
    r, g, b = lin
    X = r * 0.4124 + g * 0.3576 + b * 0.1805
    Y = r * 0.2126 + g * 0.7152 + b * 0.0722
    Z = r * 0.0193 + g * 0.1192 + b * 0.9505
    s = X + Y + Z or 1
    return {"x": round(X / s, 4), "y": round(Y / s, 4)}


def rgbw_to_css(c):
    r, g, b = rgbw_to_rgb(tuple(int(v) for v in c))
    return "#%02x%02x%02x" % (r, g, b)


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
