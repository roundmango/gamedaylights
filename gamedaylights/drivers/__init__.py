"""Device types. A device in config.json looks like:

  {"id": "d1", "type": "twinkly", "host": "192.168.x.x", "name": "Tree", "brightness": 1.0}
  {"id": "d2", "type": "wled", "host": "...", "layout": {"turns": 1, "reverse": false}, "udp_port": 21324}
  {"id": "d3", "type": "hue", "host": "...", "key": "<app key>", "lights": {"<light id>": "team" | "flash" | "tv"}}
  {"id": "d4", "type": "preview", "leds": 100}
  {"id": "d5", "type": "nanoleaf", "host": "...", "key": "<auth token>"}
  {"id": "d6", "type": "govee", "host": "...", "role": "team" | "flash"}
  {"id": "d7", "type": "homeassistant", "host": "supervisor" | "http://...:8123", "key": "<long-lived token>",
   "lights": {"light.kitchen": "team" | "flash"}}
  {"id": "d8", "type": "sonos", "host": "...", "player": "RINCON_...", "volume": 40}   (a speaker for sounds)
  {"id": "d9", "type": "syncbox", "host": "...", "key": "<access token>", "when": "big" | "scores"}
     (Hue Sync Box: pauses syncing so the bridge's "tv" role lights can celebrate, then resumes)

layout (pixel devices): turns = how many times the string winds round (a tree), 1 for a straight strip.
"""
from . import govee, homeassistant, hue, nanoleaf, preview, sonos, syncbox, twinkly, wled

TYPES = {"twinkly": twinkly.Twinkly, "wled": wled.WLED, "hue": hue.Hue, "nanoleaf": nanoleaf.Nanoleaf,
         "govee": govee.Govee, "homeassistant": homeassistant.HomeAssistant,
         "preview": preview.Preview, "sonos": sonos.Sonos, "syncbox": syncbox.SyncBox}
PROBES = {"twinkly": twinkly.probe, "wled": wled.probe, "hue": hue.probe, "nanoleaf": nanoleaf.probe, "govee": govee.probe,
          "homeassistant": homeassistant.probe, "sonos": sonos.probe, "syncbox": syncbox.probe}
PAIRERS = {"hue": hue.pair, "nanoleaf": nanoleaf.pair, "syncbox": syncbox.pair}   # one attempt each: key/token, or None while waiting for the button


def build(cfg, state):
    out = []
    for d in cfg["devices"]:
        if d.get("enabled", True) and d.get("type") in TYPES:
            out.append(TYPES[d["type"]](d, state))
    return out
