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


def icon_image(size=64):
    """Three glowing 'bulbs' on a dark disc (same as the web favicon)."""
    from PIL import Image, ImageDraw
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([s * 0.03, s * 0.03, s * 0.97, s * 0.97], fill=(20, 39, 58, 255))
    for cx, cy, col in ((0.31, 0.38, (63, 155, 42)), (0.69, 0.38, (47, 111, 224)), (0.5, 0.69, (245, 184, 0))):
        r = s * 0.14
        d.ellipse([s * cx - r, s * cy - r, s * cx + r, s * cy + r], fill=col + (255,))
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
