"""Device types. A device in config.json looks like:

  {"id": "d1", "type": "twinkly", "host": "192.168.x.x", "name": "Tree", "brightness": 1.0}
  {"id": "d2", "type": "wled", "host": "...", "layout": {"turns": 1, "reverse": false}, "udp_port": 21324}
  {"id": "d3", "type": "hue", "host": "...", "key": "<app key>", "lights": {"<light id>": "team" | "flash"}}
  {"id": "d4", "type": "preview", "leds": 100}

layout (pixel devices): turns = how many times the string winds round (a tree), 1 for a straight strip.
"""
from . import hue, preview, twinkly, wled

TYPES = {"twinkly": twinkly.Twinkly, "wled": wled.WLED, "hue": hue.Hue, "preview": preview.Preview}
PROBES = {"twinkly": twinkly.probe, "wled": wled.probe, "hue": hue.probe}


def build(cfg, state):
    out = []
    for d in cfg["devices"]:
        if d.get("enabled", True) and d.get("type") in TYPES:
            out.append(TYPES[d["type"]](d, state))
    return out
