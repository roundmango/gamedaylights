"""Render the real effects onto a virtual tree and save GIFs for the docs.

Dev tool only (needs Pillow; the app itself has no dependencies):
    python3 tools/render_demo.py            # writes docs/images/*.gif
"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gamedaylights import colors                      # noqa: E402
from gamedaylights.drivers.base import spiral_layout  # noqa: E402
from gamedaylights.effects import THEMES, Show        # noqa: E402
from gamedaylights.leagues import LEAGUES             # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
W, H, FPS, SS = 250, 300, 12, 2   # SS = supersampling


class Tree:
    def __init__(self, n=250, turns=8):
        self.n = n
        self.y, self.a = spiral_layout(n, turns)


def frame(tree, cols, label=None):
    w, h = W * SS, H * SS
    pts = []
    for i in range(tree.n):
        ang = tree.a[i] * 2 * math.pi
        r = (1 - tree.y[i] * 0.92) * h * 0.36
        z = math.cos(ang)
        pts.append((z, w / 2 + math.sin(ang) * r, h - 30 * SS - tree.y[i] * (h - 70 * SS), cols[i]))
    pts.sort(key=lambda p: -p[0])   # back first
    glow = Image.new("RGB", (w, h))
    dots = Image.new("RGB", (w, h))
    gd, dd = ImageDraw.Draw(glow), ImageDraw.Draw(dots)
    for z, x, y, c in pts:
        rgb = colors.rgbw_to_rgb(tuple(max(0, min(255, int(v))) for v in c))
        front = (1 - z) / 2
        k = 0.35 + 0.65 * front
        col = tuple(int(v * k) for v in rgb)
        rad = (2.2 + 2.2 * front) * SS
        gd.ellipse([x - rad * 3, y - rad * 3, x + rad * 3, y + rad * 3], fill=tuple(int(v * 0.5) for v in col))
        dd.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col)
    glow = glow.filter(ImageFilter.GaussianBlur(9 * SS))
    img = Image.blend(glow, dots, 0.5)
    img = Image.eval(img, lambda v: min(255, v * 2))
    img = img.resize((W, H), Image.LANCZOS)
    if label:
        ImageDraw.Draw(img).text((10, 8), label, fill=(170, 185, 200))
    return img


def render(name, segments):
    """segments: [(show method, palette key, seconds, label, start offset[, effect length])]"""
    random.seed(7)
    tree = Tree()
    show = Show(tree)
    frames = []
    for fn, key, secs, label, start, *ln in segments:
        length = ln[0] if ln else secs + start
        show.use(colors.palette(key))
        for k in range(int(secs * FPS)):
            s = start + k / FPS
            cols = show.team(s + 1000) if fn == "team" else getattr(show, fn)(s, length)
            frames.append(frame(tree, cols, label))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.gif"
    frames = [f.quantize(64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=int(1000 / FPS), loop=0, optimize=True)
    print(path, f"{path.stat().st_size / 1e6:.1f} MB, {len(frames)} frames")


def main():
    for lg in LEAGUES.values():   # learn ESPN team colours
        lg.teams()
    render("touchdown", [("team", "nfl:SEA", 3, "Game on: team colours", 0),
                         ("touchdown", "nfl:SEA", 8, "Touchdown!", 0, 15),
                         ("touchdown", "nfl:SEA", 3, "Touchdown!", 12, 15),
                         ("team", "nfl:SEA", 1.5, "", 0)])
    render("goal", [("team", "nhl:SEA", 2, "Game on: team colours", 0),
                    ("goal", "nhl:SEA", 7, "Goal!", 0, 15),
                    ("goal", "nhl:SEA", 3, "Goal!", 12, 15),
                    ("team", "nhl:SEA", 2, "", 0)])
    render("opponent", [("field_goal", "nfl:DAL", 5, "Their field goal (their colours)", 0)])
    render("themes", [(t, None, 2.5, THEMES[t], 3) for t in
                      ("x_aurora", "x_fire", "x_snow", "x_candy", "x_sleigh", "x_bubbles", "x_fireworks", "x_rudolph")])


if __name__ == "__main__":
    main()
