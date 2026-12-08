"""Built-in sounds, synthesized here (no recordings in the repo, so no licensing questions), plus the
user's own uploads. Written once as 16-bit mono WAVs to <data>/sounds and served to speakers over HTTP.

Which sound goes with which event is picked by category, so one setting covers every league:
  big    touchdown, goal, home run ...      small  field goal, two-point, run ...
  start  kickoff, puck drop ...             flag   penalty / challenge flag
  win    the final whistle, we won          opp    the other team scores
"""
import array
import math
import random
import re
import wave

from .config import data_dir

RATE = 22050
VERSION = 1   # bump to regenerate the files after changing a sound

BUILTIN = {
    "horn": "Goal horn",
    "horn_crowd": "Goal horn + crowd",
    "airhorn": "Air horn",
    "crowd": "Crowd cheer",
    "charge": "Charge! bugle",
    "fanfare": "Victory fanfare",
    "whistle": "Referee whistle",
    "drums": "Stadium drums",
    "sad": "Sad trombone",
}
CATEGORIES = {
    "big": ("Big score (touchdown, goal, home run)", "horn_crowd"),
    "small": ("Small score (field goal, two-point)", "airhorn"),
    "start": ("Game start (kickoff, puck drop)", "charge"),
    "flag": ("Penalty / challenge flag", "whistle"),
    "win": ("Win", "fanfare"),
    "opp": ("Their score", None),
}


def category(kind, eff):
    """Sound category for an event kind and its Effect."""
    if kind.startswith("opp_"):
        return "opp"
    if kind in ("win", "win_short"):
        return "win"
    if kind == "loss":
        return None
    if kind in ("flag", "challenge"):
        return "flag"
    if eff.pixels == "kickoff" and eff.room == 0:
        return "start"
    if eff.room >= 3 or eff.pixels == "touchdown":
        return "big"
    if eff.room or eff.pixels == "field_goal":   # (an extra point: no sound, the touchdown just had one)
        return "small"
    return None


def folder():
    d = data_dir() / "sounds"
    (d / "custom").mkdir(parents=True, exist_ok=True)
    return d


def safe_name(name):
    """Uploaded file name -> something safe to store and serve."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", name.rsplit("/", 1)[-1]).strip("._") or "sound"
    if not re.search(r"\.(mp3|wav|m4a|aac|ogg|flac)$", base, re.I):
        raise ValueError("use an mp3, wav, m4a, aac, ogg or flac file")
    return base[-80:]


def path_for(ref):
    """'horn' -> builtin file; 'custom/x.mp3' -> upload. None if it doesn't exist."""
    if not ref:
        return None
    d = folder()
    if ref.startswith("custom/"):
        try:
            p = d / "custom" / safe_name(ref[7:])
        except ValueError:
            return None
    elif ref in BUILTIN:
        p = d / f"{ref}.wav"
    else:
        return None
    return p if p.exists() else None


def customs():
    return sorted(p.name for p in (folder() / "custom").iterdir() if p.is_file())


def ensure():
    """Write the built-in sounds if they're missing or out of date."""
    d = folder()
    stamp = d / ".version"
    if stamp.exists() and stamp.read_text().strip() == str(VERSION) and all((d / f"{k}.wav").exists() for k in BUILTIN):
        return
    random.seed(7)
    for k in BUILTIN:
        write(d / f"{k}.wav", globals()["s_" + k]())
    stamp.write_text(str(VERSION))


def write(path, samples):
    peak = max(1e-9, max(abs(x) for x in samples))
    pcm = array.array("h", (int(32000 * x / peak * 0.9) for x in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


# ---------- synthesis ----------
def env(t, length, attack=0.02, release=0.3):
    if t < attack:
        return t / attack
    if t > length - release:
        return max(0.0, (length - t) / release)
    return 1.0


def brass(freqs, length, harmonics=10, vibrato=0.0, bright=1.0):
    """A brassy tone (stacked harmonics, falling off), one or more pitches at once."""
    out = []
    n = int(length * RATE)
    for i in range(n):
        t = i / RATE
        v = 0.0
        for f in freqs:
            ff = f * (1 + vibrato * math.sin(2 * math.pi * 5.5 * t))
            for h in range(1, harmonics + 1):
                v += math.sin(2 * math.pi * ff * h * t) / (h ** (1.6 / bright))
        out.append(v * env(t, length, 0.04, min(0.25, length / 3)))
    return out


def noise_cheer(length):
    """Crowd: filtered noise that swells and fades, with a few 'whoo' tones riding on it."""
    out, lp, lp2 = [], 0.0, 0.0
    n = int(length * RATE)
    whoos = [(random.uniform(0.3, length - 1.2), random.uniform(500, 900)) for _ in range(6)]
    for i in range(n):
        t = i / RATE
        x = random.uniform(-1, 1)
        lp += 0.25 * (x - lp)       # take the hiss off
        lp2 += 0.02 * (x - lp2)     # rumble
        swell = min(1.0, t / 0.6) * env(t, length, 0.01, 1.5)
        v = (lp - lp2) * (0.8 + 0.2 * math.sin(2 * math.pi * 3 * t + random.random() * 0.2))
        for s, f in whoos:
            if s < t < s + 0.9:
                k = math.sin(math.pi * (t - s) / 0.9)
                v += 0.25 * k * math.sin(2 * math.pi * (f + 120 * (t - s)) * t)
        out.append(v * swell)
    return out


def mix(*tracks, gains=None):
    n = max(len(t) for t in tracks)
    gains = gains or [1.0] * len(tracks)
    peaks = [max(1e-9, max(abs(x) for x in t)) for t in tracks]
    return [sum(g * (t[i] / p if i < len(t) else 0.0) for t, g, p in zip(tracks, gains, peaks)) for i in range(n)]


def seq(notes, gap=0.0):
    """[(freqs, seconds)] one after another."""
    out = []
    for freqs, length in notes:
        out += brass(freqs, length) if freqs else [0.0] * int(length * RATE)
        out += [0.0] * int(gap * RATE)
    return out


def note(name):
    names = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    n, octave = name[:-1], int(name[-1])
    semis = names[n[0]] + (1 if "#" in n else -1 if n.endswith("b") else 0) + (octave - 4) * 12
    return 440.0 * 2 ** (semis / 12)


def s_horn():   # deep, slightly sour arena horn
    return brass([note("A2"), note("C#3") * 1.004, note("E3")], 3.2, harmonics=14, vibrato=0.002, bright=1.4)


def s_crowd():
    return noise_cheer(4.5)


def s_horn_crowd():
    return mix(s_horn(), noise_cheer(5.0), gains=[1.0, 0.7])


def s_airhorn():   # three blasts
    blast = brass([note("A#4"), note("C#5") * 1.01], 0.35, harmonics=12, bright=2.2)
    long = brass([note("A#4"), note("C#5") * 1.01], 1.1, harmonics=12, bright=2.2)
    sil = [0.0] * int(0.08 * RATE)
    return blast + sil + blast + sil + long


def s_charge():   # the bugle call: G C E G . E G
    return seq([([note("G4")], 0.18), ([note("C5")], 0.18), ([note("E5")], 0.18), ([note("G5")], 0.38),
                ([note("E5")], 0.16), ([note("G5")], 0.9)], gap=0.03)


def s_fanfare():
    return seq([([note("C5")], 0.16), ([note("C5")], 0.16), ([note("C5")], 0.16), ([note("C5"), note("E5")], 0.5),
                ([note("G#4"), note("C5")], 0.45), ([note("A#4"), note("D5")], 0.45),
                ([note("C5"), note("E5"), note("G5")], 1.4)], gap=0.04)


def s_whistle():   # two short tweets and a long one, with the pea's trill
    out = []
    for length in (0.18, 0.18, 0.8):
        for i in range(int(length * RATE)):
            t = i / RATE
            f = 2900 + 250 * math.sin(2 * math.pi * 38 * t)
            out.append((math.sin(2 * math.pi * f * t) + 0.15 * random.uniform(-1, 1)) * env(t, length, 0.01, 0.05))
        out += [0.0] * int(0.09 * RATE)
    return out


def s_drums():   # boom, boom, BOOM
    out = []
    for k, gap in ((0.7, 0.32), (0.7, 0.32), (1.0, 0.9)):
        for i in range(int(gap * RATE)):
            t = i / RATE
            f = 55 + 70 * math.exp(-t * 30)
            out.append(k * math.sin(2 * math.pi * f * t) * math.exp(-t * 5) + 0.05 * random.uniform(-1, 1) * math.exp(-t * 40))
    return out


def s_sad():   # wah wah wah waaah
    notes = [("D4", 0.42), ("C#4", 0.42), ("C4", 0.42)]
    out = seq([([note(n)], l) for n, l in notes], gap=0.05)
    out += brass([note("B3")], 1.5, vibrato=0.012, bright=0.9)
    return out
