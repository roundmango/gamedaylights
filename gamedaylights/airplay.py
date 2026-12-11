"""Music from AirPlay: the visualizer without a microphone.

An AirPlay receiver (shairport-sync, set to its "pipe" output) shows up on phones as another speaker, e.g.
"Tree". Play to it together with the real speakers and AirPlay keeps them all in step; the receiver writes
the audio (raw 16-bit stereo, 44.1 kHz: set output_format = "S16_LE" and output_rate = 44100 in its pipe
section, as newer versions default to 32-bit 48 kHz) to a named pipe instead of playing it, and this reads that pipe and
feeds the same visualizer as the phone mic (Engine.heard), about 30 times a second.

Set AIRPLAY_PIPE to the pipe's path to turn it on. Stdlib only: a small FFT on a downsampled window.

With the receiver's metadata pipe on too (include_cover_art), the track's title / artist and album cover come
through; the visualizer then takes its colours from the cover (needs Pillow to read the image; without it the
usual colours are kept).
"""
import array
import base64
import colorsys
import io
import re
import cmath
import math
import os
import sys
import threading
import time

from .util import log

RATE = 44100
DOWN = 4                 # average 4 samples: 11025 Hz, enough for 50 Hz .. 5 kHz
N = 512                  # FFT window: 46 ms at 11025 Hz
HOP = RATE // 30         # analyse every 1/30 s of audio
NB = 8
EDGES = [50 * (100 ** (i / NB)) for i in range(NB + 1)]   # log-spaced 50 Hz .. 5 kHz
WINDOW = [0.5 - 0.5 * math.cos(2 * math.pi * i / (N - 1)) for i in range(N)]


def fft(x):
    """Radix-2 FFT of a list of floats (len a power of two). Returns complex bins."""
    n = len(x)
    a = [complex(v) for v in x]
    j = 0
    for i in range(1, n):   # bit reversal
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        w = cmath.exp(-2j * math.pi / size)
        half = size // 2
        tw = [w ** k for k in range(half)]
        for start in range(0, n, size):
            for k in range(half):
                u, v = a[start + k], a[start + k + half] * tw[k]
                a[start + k], a[start + k + half] = u + v, u - v
        size *= 2
    return a


class Analyser:
    """Band levels (0..1, each scaled to its own recent range), loudness and a bass-hit beat counter."""

    def __init__(self):
        self.buf = []   # downsampled mono samples, -1..1
        self.bmax, self.bmin = [0.3] * NB, [0.05] * NB
        self.avg, self.beat, self.last_beat, self.peak = 0.0, 0, 0.0, 0.02
        hz = (RATE / DOWN) / N
        self.bins = [(max(1, int(EDGES[b] / hz)), max(int(EDGES[b] / hz) + 1, int(EDGES[b + 1] / hz))) for b in range(NB)]

    def feed(self, pcm):
        """pcm: array('h') of interleaved stereo samples."""
        step = 2 * DOWN
        for i in range(0, len(pcm) - step + 1, step):
            self.buf.append(sum(pcm[i:i + step]) / (step * 32768.0))
        if len(self.buf) > N:
            del self.buf[:len(self.buf) - N]

    def analyse(self, now):
        if len(self.buf) < N:
            return None
        x = self.buf[-N:]
        rms = math.sqrt(sum(v * v for v in x) / N)
        if rms < 1e-4:
            return None   # silence (paused): let the visualizer fade out
        spec = fft([v * w for v, w in zip(x, WINDOW)])
        bands = []
        for b, (lo, hi) in enumerate(self.bins):
            mag = max(abs(spec[i]) for i in range(lo, hi))
            v = max(0.0, min(1.0, (20 * math.log10(mag + 1e-9) + 30) / 70))   # dB, -30 .. +40 -> 0..1
            self.bmax[b] = max(v, self.bmax[b] * 0.997, self.bmin[b] + 0.15)
            self.bmin[b] = min(v, self.bmin[b] + 0.0008)
            bands.append(max(0.0, min(1.0, (v - self.bmin[b]) / (self.bmax[b] - self.bmin[b]))) ** 1.5)
        bass = sum(bands[:2]) / 2
        if bass > self.avg * 1.25 + 0.05 and now - self.last_beat > 0.28:
            self.beat, self.last_beat = self.beat + 1, now
        self.avg = self.avg * 0.94 + bass * 0.06
        self.peak = max(rms, self.peak * 0.998, 0.005)
        return min(1.0, rms / self.peak), self.beat, bands


def run(path, engine, offset=0.0):
    """Read the pipe forever (it closes and reopens as AirPlay sessions come and go)."""
    a = Analyser()
    chunk = HOP * 4   # bytes: 2 channels x 2 bytes
    while True:
        try:
            if not os.path.exists(path):
                time.sleep(5)
                continue
            with open(path, "rb", buffering=0) as f:   # blocks until the receiver opens it
                log(f"airplay: listening on {path}")
                pending = b""
                while True:
                    data = f.read(chunk - len(pending))
                    if not data:
                        break   # receiver went away
                    pending += data
                    if len(pending) < chunk:
                        continue
                    pcm = array.array("h", pending)
                    if sys.byteorder != "little":
                        pcm.byteswap()
                    pending = b""
                    a.feed(pcm)
                    r = a.analyse(time.time())
                    if r:
                        if offset > 0:
                            threading.Timer(offset, engine.heard, r).start()
                        else:
                            engine.heard(*r)
        except Exception as e:
            log("airplay:", e)
            time.sleep(5)


# ---- track info and album art (the receiver's metadata pipe) ----
ITEM = re.compile(rb"<item><type>([0-9a-f]{8})</type><code>([0-9a-f]{8})</code><length>(\d+)</length>"
                  rb"(?:\s*<data encoding=\"base64\">\s*(.*?)</data>)?\s*</item>", re.S)
FIELDS = {"minm": "title", "asar": "artist", "asal": "album"}


def parse_items(buf):
    """Complete <item>s in buf: ([(type, code, data bytes)], the rest of buf)."""
    out, end = [], 0
    for m in ITEM.finditer(buf):
        data = base64.b64decode(re.sub(rb"\s", b"", m.group(4))) if m.group(4) else b""
        out.append((bytes.fromhex(m.group(1).decode()).decode("latin-1"),
                    bytes.fromhex(m.group(2).decode()).decode("latin-1"), data))
        end = m.end()
    return out, buf[end:]


def album_colours(img_bytes, n=5):
    """The cover's n most striking colours, made vivid enough for LEDs. None without Pillow or for a bad image.
    Small bright highlights count for a lot (a stage light on a dark cover); a cover with only one or two
    colours gets related shades (deeper, lighter, neighbouring hues) rather than the same colour repeated."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        return None
    im.thumbnail((64, 64))
    q = im.quantize(colors=32)
    pal = q.getpalette()
    picks = []
    for count, idx in q.getcolors():
        r, g, b = pal[idx * 3: idx * 3 + 3]
        h, sat, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if v < 0.1:
            continue   # near-black: LEDs can't show it
        picks.append((math.sqrt(count) * (0.2 + sat) * v * v, h, sat, v))
    picks.sort(reverse=True)
    out = []
    for _, h, sat, v in picks:
        grey = sat < 0.15
        if any((grey and g2) or (not grey and not g2 and min(abs(h - h2), 1 - abs(h - h2)) < 0.07)
               for h2, _, g2 in out):
            continue   # too close to one we have
        out.append((h, sat, grey))
        if len(out) == n:
            break
    if not out:
        return None
    vivid = lambda h, sat, grey: colorsys.hsv_to_rgb(h, 0.3 if grey else min(1.0, sat * 1.6 + 0.2), 1.0)
    cols = [vivid(*c) for c in out]
    base = next((c for c in out if not c[2]), out[0])
    extra = [(base[0] - 0.03, 1.0, 0.75), (base[0], 0.35, 1.0), (base[0] + 0.04, 1.0, 1.0), (base[0] - 0.06, 1.0, 1.0)]
    while len(cols) < n:   # shades of the main colour: deeper, a pale tint, its neighbours
        h, sat, v = extra[len(cols) % len(extra)]
        cols.append(tuple(x * v for x in colorsys.hsv_to_rgb(h % 1, sat, 1.0)))
    return [tuple(int(x * 255) for x in c) for c in cols]


def run_metadata(path, engine):
    track = {}
    while True:
        try:
            if not os.path.exists(path):
                time.sleep(5)
                continue
            with open(path, "rb", buffering=0) as f:
                buf = b""
                while True:
                    data = f.read(65536)
                    if not data:
                        break
                    buf += data
                    items, buf = parse_items(buf)
                    if len(buf) > 8_000_000:
                        buf = b""   # garbage: start over
                    for typ, code, val in items:
                        if typ == "core" and code in FIELDS:
                            track[FIELDS[code]] = val.decode("utf-8", "replace")
                        elif typ == "ssnc" and code == "mden":   # end of a track's metadata
                            engine.now_playing(dict(track))
                        elif typ == "ssnc" and code == "PICT":   # the cover (empty: this track has none)
                            engine.now_playing(dict(track), art=val, colours=album_colours(val) if val else None)
                        elif typ == "ssnc" and code == "pend":   # session over
                            track = {}
        except Exception as e:
            log("airplay metadata:", e)
            time.sleep(5)


def start(engine):
    path = os.environ.get("AIRPLAY_PIPE")
    if path:
        offset = float(os.environ.get("AIRPLAY_OFFSET") or 0)
        threading.Thread(target=run, args=(path, engine, offset), daemon=True, name="airplay").start()
        meta = os.environ.get("AIRPLAY_METADATA") or os.path.join(os.path.dirname(path), "metadata")
        threading.Thread(target=run_metadata, args=(meta, engine), daemon=True, name="airplay-meta").start()
