"""python -m gamedaylights [serve | discover | test EFFECT | tray]

  serve     (default) run the lights and the web page (PORT, default 8080)
  discover  list lights found on the network
  test      play one effect on the configured lights, e.g.  test nfl:td  or  test nhl:goal
  tray      desktop app with a menu-bar / tray icon (needs: pip install pystray pillow)

Data (config, state) lives in $GAMEDAYLIGHTS_DATA, default ./data.
"""
import json
import os
import signal
import sys
import time

from . import airplay, colors, discovery
from .config import Config, State
from .engine import Engine
from .leagues import LEAGUES
from .server import App, serve
from .util import log


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "serve"
    if cmd in ("-h", "--help", "help"):
        print(__doc__)
        return
    if cmd == "tray":
        from .tray import main as tray_main
        tray_main()
        return
    if cmd == "discover":
        print(json.dumps(discovery.all_devices(), indent=2))
        return
    cfg, state = Config(), State()
    engine = Engine(cfg, state)
    if cmd == "test":
        lid, _, kind = (argv[1] if len(argv) > 1 else "nfl:td").partition(":")
        lg = LEAGUES[lid]
        engine.load_devices()
        key = next((k for k in cfg["teams"] if k.startswith(lid + ":")), None)
        lg.teams()
        pal = colors.palette(key)
        engine.use(pal)
        engine.take_over()
        try:
            for d in engine.scenes:
                d.team(pal)
            engine.team_frames(time.time() + 4)
            engine.play(lg, kind, pal, pal)
            engine.team_frames(time.time() + 4)
        finally:
            engine.release()
        return
    if cmd != "serve":
        print(__doc__)
        sys.exit(2)
    port = int(os.environ.get("PORT") or 8080)
    airplay.start(engine)   # AIRPLAY_PIPE set: music played to an AirPlay receiver drives the visualizer
    try:
        app = App(cfg, state, engine)
        serve(app, port)
        app.plex.start()   # Plex: poster colours while you watch (does nothing until it's set up and on)
    except OSError as e:
        sys.exit(f"can't start the web page on port {port}: {e}")
    # docker stop / Home Assistant stopping the add-on / Ctrl-C: give every light back before exiting
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    try:
        engine.run_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        log("stopping: giving the lights back")
        engine.release()


if __name__ == "__main__":
    main()
