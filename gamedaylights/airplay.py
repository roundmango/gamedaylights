"""Music from AirPlay: the visualizer without a microphone.

An AirPlay receiver (shairport-sync, set to its "pipe" output) shows up on phones as another speaker, e.g.
"Tree". Play to it together with the real speakers and AirPlay keeps them all in step; the receiver writes
the audio (raw 16-bit stereo, 44.1 kHz) to a named pipe instead of playing it, and this reads that pipe and
feeds the same visualizer as the phone mic (Engine.heard), about 30 times a second.

Set AIRPLAY_PIPE to the pipe's path to turn it on. Stdlib only: a small FFT on a downsampled window.
"""
import array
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


def start(engine):
    path = os.environ.get("AIRPLAY_PIPE")
    if path:
        offset = float(os.environ.get("AIRPLAY_OFFSET") or 0)
        threading.Thread(target=run, args=(path, engine, offset), daemon=True, name="airplay").start()
