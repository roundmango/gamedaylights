"""Sonos speakers (S2): sounds play as an "audio clip" over whatever is on (the TV, music), which dips
for the clip and carries on afterwards. Uses the speaker's local API on port 1443 (self-signed
certificate) and the public API key the Sonos apps and Home Assistant use for local control.

The speaker fetches the sound from our web server, so it must be able to reach this machine:
config "sound_url" (e.g. http://192.168.1.20:8080) says where that is.
"""
import json
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..util import log
from .base import Driver

KEY = "123e4567-e89b-12d3-a456-426655440000"
CTX = ssl._create_unverified_context()


def api(host, path, body=None, timeout=4):
    r = urllib.request.Request(f"https://{host}:1443/api/v1/{path}", method="POST" if body is not None else "GET",
                               data=json.dumps(body).encode() if body is not None else None,
                               headers={"X-Sonos-Api-Key": KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout, context=CTX) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:   # the speaker said no: pass on its reason (errorCode)
        try:
            why = json.load(e).get("errorCode") or e.reason
        except ValueError:
            why = e.reason
        raise RuntimeError(f"the speaker refused ({e.code} {why})") from None
    except (urllib.error.URLError, OSError) as e:
        raise ConnectionError(f"can't reach the Sonos at {host} (is it on and on this network? "
                              "S1 speakers can't play sounds)") from e


def probe(host):
    d = api(host, "players/local/info")
    dev = d.get("device") or {}
    caps = dev.get("capabilities") or []
    if "AUDIO_CLIP" not in caps:
        raise ValueError("this Sonos can't play sound clips (S1 or a Sub)")
    if "PLAYBACK" not in caps:   # a surround or Sub of a home theatre: add the soundbar instead
        raise ValueError("this Sonos is a surround or Sub; add the soundbar it belongs to")
    return {"type": "sonos", "name": f"{dev.get('name') or 'Sonos'} ({dev.get('modelDisplayName') or 'Sonos'})",
            "player": d.get("playerId")}


def discover(timeout=2.0):
    """SSDP search for Sonos players: [{type, host, name}]."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.5)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    msg = (b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\n'
           b'ST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n')
    found, end = {}, time.time() + timeout
    try:
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        while time.time() < end:
            try:
                _, (ip, _) = s.recvfrom(2048)
                found[ip] = {"type": "sonos", "host": ip, "name": "Sonos"}
            except socket.timeout:
                continue
    finally:
        s.close()
    def named(ip):   # its real name; leave out speakers that can't play clips (S1, Sub, surrounds)
        try:
            return dict(found[ip], name=probe(ip)["name"])
        except Exception as e:
            log(f"sonos {ip}: left out ({e})")
            return None
    with ThreadPoolExecutor(8) as ex:
        return [d for d in ex.map(named, found) if d]


class Sonos(Driver):
    type, kind = "sonos", "speaker"
    plays_sound = True

    def __init__(self, cfg, state):
        super().__init__(cfg, state)
        self.host = cfg["host"]
        self.player = cfg.get("player")
        self.volume = int(cfg.get("volume", 40))
        self.ok = True   # it's only asked to play a clip now and then: try each time

    def start(self):
        try:
            info = probe(self.host)
            self.player = info["player"]
            self.ok, self.error = True, None
        except Exception as e:
            self.ok, self.error = False, str(e)
            log(f"sonos {self.host}: {e}")

    def play(self, url, volume=None):
        """Play the sound at url over whatever's on. Runs in the background; errors are logged."""
        threading.Thread(target=self._play, args=(url, volume), daemon=True).start()

    def send(self, url, volume=None):
        """Ask the speaker to play url now; raises with the reason if it won't."""
        if not self.player:
            self.player = probe(self.host)["player"]
        api(self.host, f"players/{self.player}/audioClip",
            {"name": "GamedayLights", "appId": "com.gamedaylights", "streamUrl": url, "clipType": "CUSTOM",
             "priority": "HIGH", "volume": max(0, min(100, int(volume if volume is not None else self.volume)))})

    def _play(self, url, volume):
        try:
            self.send(url, volume)
            self.ok, self.error = True, None
            log(f"sonos {self.name}: playing {url}")
        except Exception as e:
            self.ok, self.error = False, str(e)
            log(f"sonos {self.host}: couldn't play {url.rsplit('/', 1)[-1]}: {e}")
