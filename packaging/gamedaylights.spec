# PyInstaller spec for the desktop (tray) app.   pyinstaller --noconfirm packaging/gamedaylights.spec
# macOS: GamedayLights.app (menu-bar only, no Dock icon). Windows: single GamedayLights.exe.
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
ICONS = Path(SPECPATH) / "icons"
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "gamedaylights" / "__init__.py").read_text()).group(1)
MAC, WIN = sys.platform == "darwin", sys.platform == "win32"

a = Analysis(
    [str(Path(SPECPATH) / "tray_entry.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "gamedaylights" / "web"), "gamedaylights/web")],
    hiddenimports=["pystray._darwin"] if MAC else ["pystray._win32"] if WIN else ["pystray._xorg", "pystray._appindicator"],
    excludes=["tkinter", "unittest", "pydoc", "test"],
)
pyz = PYZ(a.pure)

if MAC:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="GamedayLights", console=False,
              icon=str(ICONS / "icon.icns"))
    coll = COLLECT(exe, a.binaries, a.datas, name="GamedayLights")
    app = BUNDLE(
        coll, name="GamedayLights.app", icon=str(ICONS / "icon.icns"),
        bundle_identifier="io.github.roundmango.gamedaylights", version=VERSION,
        info_plist={
            "LSUIElement": True,   # menu-bar app: no Dock icon
            "CFBundleShortVersionString": VERSION,
            "NSLocalNetworkUsageDescription": "GamedayLights finds and controls the smart lights on your home network.",
            "NSBonjourServices": ["_wled._tcp", "_hue._tcp", "_nanoleafapi._tcp"],
            "NSHumanReadableCopyright": "MIT licence",
        },
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="GamedayLights", console=False,
              icon=str(ICONS / ("icon.ico" if WIN else "icon.png")))
