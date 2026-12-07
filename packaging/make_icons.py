"""Generate the app icons (packaging/icons/) from the same drawing as the tray icon. Needs Pillow."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gamedaylights.tray import icon_image  # noqa: E402

out = Path(__file__).resolve().parent / "icons"
out.mkdir(exist_ok=True)
big = icon_image(1024)
big.save(out / "icon.png")
big.save(out / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
big.save(out / "icon.icns")
print("icons written to", out)
