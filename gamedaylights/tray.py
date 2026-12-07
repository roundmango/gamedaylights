"""Desktop app: runs GamedayLights with a menu-bar / system-tray icon (Windows, macOS, Linux).

    python -m gamedaylights tray      (needs: pip install pystray pillow)

Same engine and web page as `serve`; settings live in the user's app-data folder
(~/Library/Application Support/GamedayLights, %APPDATA%\\GamedayLights, ~/.local/share/gamedaylights).
"""
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import config

APP_NAME = "GamedayLights"
BUNDLE_ID = "io.github.roundmango.gamedaylights"


# ---------- helpers ----------
def free_port(start=8080, tries=20):
    for p in range(start, start + tries):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("0.0.0.0", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    raise OSError(f"no free port between {start} and {start + tries - 1}")


def lan_ip():
    """This machine's address on the home network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))   # TEST-NET address: only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# The "In sync" logo: lights draped over a TV that's celebrating. The same drawing as web/favicon.svg
# (a 120 x 120 grid), so the tray, app and add-on icons match the web page.
NAVY, NAVY2, AMBER, CREAM, STEEL = (10, 20, 32), (20, 39, 58), (255, 181, 71), (255, 244, 220), (94, 117, 144)
BULBS = [(25.5, 27.5, AMBER), (37, 30, CREAM), (50.8, 26.4, AMBER), (69.2, 26.4, CREAM), (83, 30, AMBER), (94.5, 27.5, CREAM)]


def icon_image(size=64, background=True, square=False):
    """The logo as a Pillow image. background=False leaves out the navy tile (for wide logo images);
    square=True fills the corners too (phones round home-screen icons themselves)."""
    import math
    from PIL import Image, ImageDraw
    k = size * 4 / 120   # drawn 4x larger, then shrunk: smooth edges
    img = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    P = lambda *xy: [v * k for v in xy]

    def line(x1, y1, x2, y2, w, col):   # with round ends
        d.line(P(x1, y1, x2, y2), fill=col, width=max(1, round(w * k)))
        for x, y in ((x1, y1), (x2, y2)):
            d.ellipse(P(x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=col)

    if background:
        d.rounded_rectangle(P(0, 0, 120, 120), radius=0 if square else 26 * k, fill=NAVY)
    d.rounded_rectangle(P(13, 37, 107, 101), radius=14 * k, fill=CREAM)          # the TV: cream frame ...
    d.rounded_rectangle(P(19, 43, 101, 95), radius=8 * k, fill=NAVY2)            # ... round a dark screen
    d.rounded_rectangle(P(44, 102, 76, 108), radius=3 * k, fill=STEEL)          # stand
    for i in range(8):                                                           # the celebration on screen
        a = math.radians(i * 45 + 22.5)
        line(60 + 8 * math.cos(a), 69 + 8 * math.sin(a), 60 + 19 * math.cos(a), 69 + 19 * math.sin(a), 5, AMBER)
    d.ellipse(P(56, 65, 64, 73), fill=CREAM)
    wire = []                                                                    # the light string over the top
    for (x0, y0), (cx, cy), (x1, y1) in (((14, 20), (37, 34), (60, 20)), ((60, 20), (83, 34), (106, 20))):
        for j in range(21):
            t = j / 20
            wire.append(((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1,
                         (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1))
    d.line([v * k for xy in wire for v in xy], fill=STEEL, width=max(1, round(2.4 * k)), joint="curve")
    for x, y, col in BULBS:
        d.ellipse(P(x - 5, y - 5, x + 5, y + 5), fill=col)
    return img.resize((size, size), Image.LANCZOS)


def redirect_output():
    """Windowed builds have no console: keep a log file next to the settings."""
    path = config.data_dir() / "gamedaylights.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.exists() and path.stat().st_size > 5_000_000:
            path.replace(path.with_suffix(".log.1"))
    except OSError:
        pass
    f = open(path, "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = f
    return path


# ---------- start at login ----------
def _launch_command():
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        if sys.platform == "darwin":   # .../GamedayLights.app/Contents/MacOS/GamedayLights
            app = next((p for p in exe.parents if p.suffix == ".app"), None)
            if app:
                return ["/usr/bin/open", "-a", str(app)]
        return [str(exe)]
    py = Path(sys.executable)
    if sys.platform == "win32" and (py.parent / "pythonw.exe").exists():
        py = py.parent / "pythonw.exe"
    return [str(py), "-m", "gamedaylights", "tray"]


def _source_dir():
    return str(Path(__file__).resolve().parent.parent)


def _mac_plist():
    return Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"


def _linux_desktop():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "gamedaylights.desktop"


def login_enabled():
    try:
        if sys.platform == "darwin":
            return _mac_plist().exists()
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, APP_NAME)
                return True
        return _linux_desktop().exists()
    except OSError:
        return False


def set_login(on):
    cmd = _launch_command()
    if sys.platform == "darwin":
        import plistlib
        p = _mac_plist()
        if on:
            p.parent.mkdir(parents=True, exist_ok=True)
            plist = {"Label": BUNDLE_ID, "ProgramArguments": cmd, "RunAtLoad": True}
            if not getattr(sys, "frozen", False):
                plist["WorkingDirectory"] = _source_dir()
            with open(p, "wb") as f:
                plistlib.dump(plist, f)
        elif p.exists():
            p.unlink()
    elif sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
    else:
        p = _linux_desktop()
        if on:
            p.parent.mkdir(parents=True, exist_ok=True)
            extra = "" if getattr(sys, "frozen", False) else f"Path={_source_dir()}\n"
            p.write_text(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec={subprocess.list2cmdline(cmd)}\n"
                         f"{extra}X-GNOME-Autostart-enabled=true\n")
        elif p.exists():
            p.unlink()


# ---------- the app ----------
def main():
    config.APP_MODE = True
    if getattr(sys, "frozen", False) or sys.stdout is None:
        redirect_output()
    try:
        import pystray
    except ImportError:
        sys.exit("The tray app needs pystray and Pillow:  pip install pystray pillow")

    from .config import Config, State
    from .engine import Engine
    from .server import App, serve
    from .util import log

    cfg, state = Config(), State()
    engine = Engine(cfg, state)
    port = int(os.environ.get("PORT") or 0) or free_port(8080)
    try:
        serve(App(cfg, state, engine), port)
    except OSError as e:
        sys.exit(f"can't start the web page on port {port}: {e}")
    threading.Thread(target=engine.run_forever, daemon=True).start()
    local_url = f"http://localhost:{port}/"
    phone_url = f"http://{lan_ip()}:{port}/"
    log(f"{APP_NAME} tray: {local_url} (phone: {phone_url}), data in {config.data_dir()}")

    if not cfg["setup_done"]:
        threading.Timer(1.0, lambda: webbrowser.open(local_url + "setup")).start()

    def quit_app(icon, item=None):
        log("quitting: giving the lights back")
        # stop the engine from taking the lights again, then restore them
        engine.take_over = lambda *a, **k: None
        engine.keepalive = lambda *a, **k: None
        engine.draw = lambda *a, **k: None
        engine.request("stop")
        time.sleep(0.3)
        try:
            engine.release()
        except Exception as e:
            log("release error:", e)
        icon.stop()
        os._exit(0)

    def toggle_login(icon, item):
        try:
            set_login(not login_enabled())
        except Exception as e:
            log("start-at-login error:", e)

    menu = pystray.Menu(
        pystray.MenuItem(f"Open {APP_NAME}", lambda icon, item: webbrowser.open(local_url), default=True),
        pystray.MenuItem(f"On your phone: {phone_url}", lambda icon, item: webbrowser.open(phone_url)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Start at login", toggle_login, checked=lambda item: login_enabled()),
        pystray.MenuItem("Quit", quit_app),
    )
    icon = pystray.Icon("gamedaylights", icon_image(), APP_NAME, menu)
    icon.run()   # blocks; on macOS this must be the main thread


if __name__ == "__main__":
    main()
