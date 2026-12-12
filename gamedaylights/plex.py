"""Plex: light the tree in the colours of the poster of what you're watching.

Every POLL seconds this asks the Plex server what's playing (/status/sessions). Only movies and TV episodes
played by the allowed Plex users count (by default just the server owner, user id "1": friends streaming
from your server don't change your lights). For one of those, the poster (a show's own poster for an
episode, else the item's thumb, else its background art) is fetched through Plex's image transcoder as a
small PNG, decoded here (stdlib zlib, no Pillow), and turned into a few colours and a motion:

  * near-black, grey and white pixels are dropped; the rest go into a hue histogram weighted by area and
    vividness, and the strongest peaks (about 20+ degrees apart, at most 5, each at least 6 %) become the colours;
  * each is lifted to near full brightness and at least medium saturation (LEDs show dark colours as off);
  * a poster with one or two hues gets neighbouring shades so the tree isn't one flat colour; a black and
    white poster gets soft warm and cool whites;
  * the tree shows them in one calm look (effects.Show.poster): the colours blended into each other,
    drifting slowly round and up the tree, with slow cross-fades in and out. The mood only sets the pace:
    mostly red / orange / yellow goes round in 30 s, mostly blue / teal / violet or a dark poster in 55 s,
    anything else in 40 s. No flicker, no twinkle, no black gaps.

Paused still counts as watching: the tree shows "intermission" (a warm gold ribbon winding up the tree
over the poster colours turned down low) until you play again. When nothing of yours has played for GRACE seconds the look ends and the
engine goes back to the theme that was set (or lets the lights go if none was).
"""
import colorsys
import json
import ipaddress
import math
import socket
import struct
import threading
import time
import urllib.parse
import urllib.request
import zlib

from .util import log

POLL = 10      # seconds between /status/sessions checks
POLL_WATCHING = 3   # ... while you're watching, so pausing and playing again show quickly
GRACE = 30     # seconds without your own session before the poster look ends
VIDEO = ("movie", "episode")
# users: "1" is the Plex server's owner. players: only these players count (hostnames, IPs, machine ids or
# player names, e.g. "Living-Room.localdomain"); empty = any player.
DEFAULTS = {"enabled": False, "url": "", "token": "", "users": ["1"], "players": []}

_known = {}   # hostname -> the last address it resolved to (used if a lookup fails)


def player_keys(players, resolve=None):
    """The set of strings a session's player can match: each entry as given (lower case) and, for hostnames,
    the address it resolves to now (else the last one known)."""
    resolve = resolve or socket.gethostbyname
    keys = set()
    for p in players or []:
        p = str(p).strip()
        if not p:
            continue
        keys.add(p.lower())
        try:
            ipaddress.ip_address(p)
            continue   # already an address
        except ValueError:
            pass
        if "." in p or p.lower().endswith("local"):
            try:
                _known[p.lower()] = resolve(p)
            except (OSError, UnicodeError):
                pass
            if _known.get(p.lower()):
                keys.add(_known[p.lower()])
    return keys


def player_matches(m, keys):
    """keys: from player_keys; None/empty = any player."""
    if not keys:
        return True
    pl = m.get("Player") or {}
    return bool({str(pl.get(k, "")).strip().lower() for k in ("address", "machineIdentifier", "title")} & keys)


# ---------- which sessions count ----------
def own_sessions(data, users, keys=None):
    """The video sessions (movies, episodes) played by the allowed users (on the allowed players, if keys),
    playing ones first. users: Plex user ids or names (as strings); keys: player_keys(); data: /status/sessions."""
    allowed = {str(u).strip().lower() for u in users or [] if str(u).strip()}
    out = []
    for m in (data or {}).get("MediaContainer", {}).get("Metadata") or []:
        if m.get("type") not in VIDEO:
            continue
        u = m.get("User") or {}
        if not ({str(u.get("id", "")).lower(), str(u.get("title", "")).lower()} & allowed):
            continue
        if not player_matches(m, keys):
            continue
        out.append(m)
    out.sort(key=lambda m: (m.get("Player") or {}).get("state") != "playing")   # (stable: paused after)
    return out


def others(data, users, keys=None):
    """How many sessions don't count (someone else's, another player, music): shown so you can see they're ignored."""
    n = len((data or {}).get("MediaContainer", {}).get("Metadata") or [])
    return n - len(own_sessions(data, users, keys))


def players_now(data, users):
    """Players the allowed users are watching on right now (any player), to pick from in Settings."""
    out = []
    for m in own_sessions(data, users):
        pl = m.get("Player") or {}
        out.append({"title": pl.get("title", ""), "product": pl.get("product", ""), "address": pl.get("address", ""),
                    "id": pl.get("machineIdentifier", ""), "state": pl.get("state", "")})
    return out


def image_paths(m):
    """Images to try, best first: an episode's show poster, the item's poster, then background art."""
    keys = ("grandparentThumb", "parentThumb", "thumb", "grandparentArt", "art") if m.get("type") == "episode" \
        else ("thumb", "art")
    seen, out = set(), []
    for k in keys:
        p = m.get(k)
        if p and p not in seen:
            seen.add(p); out.append(p)
    return out


def title_of(m):
    if m.get("type") == "episode":
        se = ""
        if m.get("parentIndex") is not None and m.get("index") is not None:
            se = f" S{m['parentIndex']}E{m['index']}"
        return f"{m.get('grandparentTitle') or ''}{se}".strip() or m.get("title", "")
    return m.get("title", "") + (f" ({m['year']})" if m.get("year") else "")


# ---------- end credits ----------
CREDITS_AFTER = 0.7     # credits markers before 70 % of the runtime are opening credits
CREDITS_GUESS = 0.04    # no closing credits marker: guess the last 4 % of the runtime


def credits_start(meta):
    """When a title's end credits start, in ms, from its library metadata (?includeMarkers=1):
    (ms, "marker") for the first credits marker after 70 % of the runtime, else (duration - 4 %, "estimate");
    (None, None) without a duration."""
    dur = meta.get("duration") or 0
    if not dur:
        return None, None
    ms = sorted(m.get("startTimeOffset", 0) for m in meta.get("Marker") or []
                if m.get("type") == "credits" and m.get("startTimeOffset", 0) >= CREDITS_AFTER * dur)
    if ms:
        return ms[0], "marker"
    return int(dur * (1 - CREDITS_GUESS)), "estimate"


NO_CREDITS = {"credits": False, "credits_at": None, "credits_from": None, "position": None, "duration": None}


# ---------- PNG (stdlib) ----------
def decode_png(data):
    """8-bit, non-interlaced PNG -> (width, height, [(r, g, b)]). None for anything else."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, plte, hdr = 8, [], None, None
    while pos + 8 <= len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", chunk)
        elif typ == b"PLTE":
            plte = chunk
        elif typ == b"IDAT":
            idat.append(chunk)
        elif typ == b"IEND":
            break
    if not hdr:
        return None
    w, h, depth, ctype, _, _, interlace = hdr
    chans = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if depth != 8 or interlace or not chans or (ctype == 3 and not plte) or w * h > 4_000_000:
        return None
    raw = zlib.decompress(b"".join(idat))
    stride, bpp = w * chans, chans
    prev, rows, p = bytearray(stride), [], 0
    for _ in range(h):
        f, line = raw[p], bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    px = []
    for line in rows:
        if ctype == 2:
            px += zip(line[0::3], line[1::3], line[2::3])
        elif ctype == 6:
            px += zip(line[0::4], line[1::4], line[2::4])
        elif ctype == 0:
            px += ((v, v, v) for v in line)
        elif ctype == 4:
            px += ((v, v, v) for v in line[0::2])
        else:
            px += (tuple(plte[3 * v:3 * v + 3]) for v in line)
    return w, h, px


def decode_image(data):
    """PNG with the stdlib; other formats (a JPEG, if Plex sent one anyway) only if Pillow happens to be there."""
    r = decode_png(data)
    if r:
        return r
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((100, 150))
        return im.width, im.height, list(im.getdata())
    except Exception:
        return None


# ---------- colours ----------
NBINS = 24          # hue histogram: 15 degrees a bin
WARM = lambda h: h < 0.14 or h >= 0.93       # red, orange, yellow
COOL = lambda h: 0.42 <= h < 0.84            # cyan, blue, violet
WHITES = [(255, 190, 120), (190, 210, 255), (255, 235, 210)]   # black and white posters: warm, cool, soft


def pick_colours(pixels, n=5):
    """A poster's pixels -> {"cols": up to n (r, g, b), "weights": their share, "motion": the mood
    ("warm" | "calm" | "cool"), "period": seconds for the slow drift to go round once (30 | 40 | 55)}."""
    bins = [[0.0, 0.0, 0.0, 0.0, 0.0] for _ in range(NBINS)]   # weight, cos, sin, sat, val (weighted sums)
    total, vsum = 0, 0.0
    for r, g, b in pixels:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        total += 1
        vsum += v
        if v < 0.16 or s < 0.2 or (s < 0.3 and v > 0.85):
            continue   # near-black, grey, near-white: LEDs can't show them as a colour
        w = (0.5 + s) * (0.6 + v)   # mostly area, nudged towards the vivid and the bright
        x = bins[int(h * NBINS) % NBINS]
        x[0] += w; x[1] += w * math.cos(h * 2 * math.pi); x[2] += w * math.sin(h * 2 * math.pi)
        x[3] += w * s; x[4] += w * v
    chroma = sum(x[0] for x in bins)
    dark = total and vsum / total < 0.3
    if not total or chroma < 0.02 * total:   # (almost) no colour: black and white, or a blank image
        return {"cols": list(WHITES), "weights": [0.4, 0.3, 0.3], "motion": "cool", "period": 55}
    smooth = [bins[i - 1][0] + 2 * bins[i][0] + bins[(i + 1) % NBINS][0] for i in range(NBINS)]
    taken, picks = set(), []
    while len(picks) < n:
        free = [i for i in range(NBINS) if i not in taken]
        if not free:
            break
        i = max(free, key=lambda j: smooth[j])
        near = [j for j in ((i - 1) % NBINS, i, (i + 1) % NBINS) if j == i or j not in taken]
        w = sum(bins[j][0] for j in near)
        if w <= 0 or (picks and w < 0.06 * chroma):
            break   # what's left is a speck: not one of the poster's colours
        for d in (-1, 0, 1):   # nothing else within about 20 degrees (red and orange are two colours)
            taken.add((i + d) % NBINS)
        h = math.atan2(sum(bins[j][2] for j in near), sum(bins[j][1] for j in near)) / (2 * math.pi) % 1
        picks.append((w, h, sum(bins[j][3] for j in near) / w, sum(bins[j][4] for j in near) / w))
    if not picks:
        return {"cols": list(WHITES), "weights": [0.4, 0.3, 0.3], "motion": "cool", "period": 55}
    picks.sort(reverse=True)
    sw = sum(p[0] for p in picks)
    warm = sum(p[0] for p in picks if WARM(p[1])) / sw
    cool = sum(p[0] for p in picks if COOL(p[1])) / sw
    # one calm drift for every poster; only its pace follows the mood (it never flickers)
    motion, period = ("warm", 30) if warm >= 0.7 else ("cool", 55) if cool >= 0.5 or dark else ("calm", 40)
    cols, weights = [], []
    for w, h, s, v in picks:
        s2 = max(0.55, min(1.0, s * 1.25 + 0.1))   # vivid enough to read as a colour on LEDs
        v2 = 0.85 + 0.15 * v                        # lifted: a dark red poster still glows red
        cols.append(tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(h, s2, v2)))
        weights.append(w / sw)
    if len(cols) < 3:   # one or two hues: add neighbouring shades of the main one so the tree has some depth
        h, s = picks[0][1], max(0.55, min(1.0, picks[0][2] * 1.25 + 0.1))
        for dh, ds in ((0.04, 0.0), (-0.04, -0.25))[:3 - len(cols)]:
            cols.append(tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb((h + dh) % 1, max(0.35, s + ds), 1.0)))
            weights.append(0.15)
        t = sum(weights)
        weights = [x / t for x in weights]
    return {"cols": cols, "weights": [round(x, 3) for x in weights], "motion": motion, "period": period}


def slots(cols, weights, n=8):
    """n positions round the tree shared out by weight (each colour at least one), same colours together,
    so the poster's main colour covers most of the tree and the accents come round in between."""
    k = [1] * len(cols)
    while sum(k) < n:
        i = max(range(len(cols)), key=lambda j: weights[j] / k[j])
        k[i] += 1
    out = []
    for c, m in zip(cols, k):
        out += [tuple(c[:3]) + (0,)] * m
    return out




# ---------- the poller ----------
class Plex:
    def __init__(self, cfg, engine):
        self.cfg, self.engine = cfg, engine
        self.looks = {}         # image path -> look (a poster doesn't change while you watch)
        self.last_mine = 0.0    # when one of your sessions was last seen
        self.status = dict({"state": "off", "error": "", "title": None, "colours": [], "motion": None, "others": 0},
                           **NO_CREDITS)
        self.credit_marks = {}  # ratingKey -> (credits start ms, "marker" | "estimate"): fetched once a title

    def settings(self):
        s = dict(DEFAULTS)
        s.update(self.cfg.get("plex") or {})
        return s

    def get(self, path, s=None, accept="application/json", timeout=8):
        s = s or self.settings()
        req = urllib.request.Request(s["url"].rstrip("/") + path,
                                     headers={"Accept": accept, "X-Plex-Token": s["token"],
                                              "X-Plex-Product": "GamedayLights", "X-Plex-Client-Identifier": "gamedaylights"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def look_for(self, m, s=None):
        """The colours and motion for a session (or library item): poster first, then art. None if no image works."""
        for path in image_paths(m):
            if path in self.looks:
                return dict(self.looks[path], title=title_of(m))
            q = urllib.parse.urlencode({"width": 100, "height": 150, "minSize": 1, "format": "png", "url": path})
            try:
                img = decode_image(self.get("/photo/:/transcode?" + q, s, accept="image/png"))
            except Exception as e:
                log(f"plex: couldn't fetch the image ({type(e).__name__})")
                continue
            if not img:
                log("plex: couldn't read the image")
                continue
            look = pick_colours(img[2])
            look.update(key=path, slots=slots(look["cols"], look["weights"]), hue_fx=None)   # (Hue's effects flicker: colours only)
            self.looks = {k: v for k, v in list(self.looks.items())[-20:]}
            self.looks[path] = look
            return dict(look, title=title_of(m))
        return None

    def preview(self, rating_key):
        """A library item's look, without touching the lights (to try the colour picking)."""
        s = self.settings()
        if not (s["url"] and s["token"]):
            raise ValueError("Set the Plex address and token first.")
        d = json.loads(self.get(f"/library/metadata/{urllib.parse.quote(str(rating_key))}", s))
        items = d.get("MediaContainer", {}).get("Metadata") or []
        if not items:
            raise ValueError("No such item.")
        look = self.look_for(items[0], s)
        if not look:
            raise ValueError("Couldn't read that poster.")
        return public_look(look)

    def credits(self, m, s=None):
        """Where you are in this session and whether its end credits are on (paused in them counts too;
        rewinding before them turns it off again). Status fields only: the lights don't change for it."""
        rk = str(m.get("ratingKey") or "")
        if rk and rk not in self.credit_marks:
            try:
                d = json.loads(self.get(f"/library/metadata/{urllib.parse.quote(rk)}?includeMarkers=1", s))
                meta = (d.get("MediaContainer", {}).get("Metadata") or [{}])[0]
            except Exception as e:
                log(f"plex: no markers for this title ({type(e).__name__})")
                meta = {}
            meta.setdefault("duration", m.get("duration"))
            self.credit_marks = dict(list(self.credit_marks.items())[-20:])
            self.credit_marks[rk] = credits_start(meta)
        at, src = self.credit_marks.get(rk, (None, None))
        pos, dur = m.get("viewOffset"), m.get("duration")
        on = at is not None and pos is not None and pos >= at
        if on != self.status.get("credits"):
            log(f"plex: {'end credits' if on else 'not in the credits'}"
                + (f" ({pos / 1000:.0f}s, credits at {at / 1000:.0f}s, {src})" if at is not None and pos is not None else ""))
        return {"credits": on, "credits_at": round(at / 1000) if at is not None else None, "credits_from": src,
                "position": round(pos / 1000) if pos is not None else None,
                "duration": round(dur / 1000) if dur else None}

    def tick(self, now=None):
        now = now or time.time()
        s = self.settings()
        st = self.status
        if not (s["enabled"] and s["url"] and s["token"]):
            if self.engine.poster:
                self.engine.set_poster(None)
            st.update(NO_CREDITS)
            st.update(state="off", title=None, colours=[], motion=None, others=0,
                      error="" if s["enabled"] is False or (s["url"] and s["token"]) else "Set the Plex address and token.")
            return
        try:
            data = json.loads(self.get("/status/sessions", s))
            st["error"] = ""
        except Exception as e:
            st["error"] = f"Can't reach Plex ({type(e).__name__})"
            log("plex:", st["error"])
            data = None
        keys = player_keys(s["players"])
        mine = own_sessions(data, s["users"], keys) if data else []
        if data is not None:
            st["others"] = others(data, s["users"], keys)
            st["players_now"] = [dict(p, on=player_matches({"Player": {"address": p["address"], "machineIdentifier": p["id"],
                                                                      "title": p["title"]}}, keys) and bool(keys))
                                 for p in players_now(data, s["users"])]
        look = None
        for m in mine:
            look = self.look_for(m, s)
            if look:
                st.update(self.credits(m, s))
                look["paused"] = (m.get("Player") or {}).get("state") == "paused"   # paused: the intermission look
                break
        if look:
            self.last_mine = now
            was = self.engine.poster or {}
            if was.get("key") != look["key"]:
                log(f"plex: matching {look['title']}: {look['motion']}, colours {look['cols']}"
                    + (" (paused)" if look["paused"] else ""))
            elif was.get("paused") != look["paused"]:
                log(f"plex: {'paused' if look['paused'] else 'resumed'} {look['title']}")
            self.engine.set_poster(look)
            st.update(state="paused" if look["paused"] else "matching",
                      **{k: v for k, v in public_look(look).items() if k in ("title", "colours", "motion", "period")})
        elif mine:   # yours, but no image could be read: keep whatever is on
            self.last_mine = now
        elif self.engine.poster and now - self.last_mine > GRACE:
            log("plex: stopped watching, back to the theme")
            self.engine.set_poster(None)
            st.update(state="idle", title=None, colours=[], motion=None, period=None, **NO_CREDITS)
        elif not self.engine.poster:
            st.update(state="idle", title=None, colours=[], motion=None, period=None, **NO_CREDITS)

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                log("plex error:", type(e).__name__, e)
            time.sleep(POLL_WATCHING if self.engine.poster else POLL)

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="plex").start()


def public_look(look):
    return {"title": look.get("title"), "motion": look["motion"], "period": look.get("period"),
            "colours": ["#%02x%02x%02x" % tuple(c[:3]) for c in look["cols"]]}
