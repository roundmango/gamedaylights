"""Music mode: between games, the tree moves with whatever a Sonos speaker is playing.

Sonos doesn't share its sound over the network, so this can't hear the beat. It reads what's playing
(UPnP on port 1400, the same local control the Sonos apps and Home Assistant use) and pulses at a tempo
picked per song, counted from the start of the song. TV sound (a soundbar's HDMI input) and line-in
don't count: only music.
"""
import hashlib
import html
import re
import threading
import time
import urllib.request

from .util import log

POLL = 2.0   # seconds between asks


def soap(host, action, timeout=3):
    body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID>'
            f'</u:{action}></s:Body></s:Envelope>')
    r = urllib.request.Request(f"http://{host}:1400/MediaRenderer/AVTransport/Control", data=body.encode(),
                               headers={"Content-Type": 'text/xml; charset="utf-8"',
                                        "SOAPACTION": f'"urn:schemas-upnp-org:service:AVTransport:1#{action}"'})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def tag(xml, name):
    m = re.search(f"<{name}>(.*?)</{name}>", xml, re.S)
    return html.unescape(m.group(1)) if m else ""


def seconds(hms):
    try:
        h, m, s = (int(x) for x in hms.split(":"))
        return h * 3600 + m * 60 + s
    except ValueError:
        return None


def tempo(song):
    """Beats per minute for a song: a steady 100..126 picked from its name, so each song keeps its own."""
    return 100 + int(hashlib.sha1(song.encode()).hexdigest(), 16) % 27


def is_music(uri):
    """TV (HDMI / optical) and line-in aren't music; an empty queue isn't either."""
    return bool(uri) and not uri.startswith(("x-sonos-htastream:", "x-rincon-stream:"))


class Music:
    """Watches one speaker in the background. beats() is where the song is, in beats (None = no music)."""

    def __init__(self, host, name=""):
        self.host, self.name = host, name
        self.song, self.bpm = None, 120
        self.pos, self.at = None, 0.0   # position (s) in the song at time `at`
        self.error = None
        self.stop_flag = threading.Event()
        threading.Thread(target=self.run, daemon=True, name="music").start()

    def stop(self):
        self.stop_flag.set()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                self.poll()
                self.error = None
            except Exception as e:
                if self.error is None:
                    log(f"music: can't read {self.host}: {type(e).__name__}: {e}")
                self.error = str(e)
                self.song = None
            self.stop_flag.wait(POLL)

    def poll(self):
        state = tag(soap(self.host, "GetTransportInfo"), "CurrentTransportState")
        p = soap(self.host, "GetPositionInfo")
        uri, now = tag(p, "TrackURI"), time.time()
        if state != "PLAYING" or not is_music(uri):
            self.song = None
            return
        meta = tag(p, "TrackMetaData")
        title, artist = tag(meta, "dc:title"), tag(meta, "dc:creator")
        song = " — ".join(x for x in (title, artist) if x) or uri
        pos = seconds(tag(p, "RelTime"))
        if song != self.song:
            self.song, self.bpm = song, tempo(song)
            self.pos, self.at = (pos or 0), now
        elif pos is not None and pos > 0 and abs(self.where(now) - pos) > 2.5:
            self.pos, self.at = pos, now   # skipped ahead / back: follow it (small drift is the 1 s rounding)
        # a grouped speaker reports no position: the clock carries on from when the song started

    def where(self, now):
        return self.pos + (now - self.at)

    def beats(self, now=None):
        if not self.song or self.pos is None:
            return None
        return self.where(now or time.time()) * self.bpm / 60
