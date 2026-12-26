import sys
from pathlib import Path

ROOT = Path(__file__).parent
ICONS = ROOT / "icons"
FONTS = ROOT / "fonts"

# The build puts the guide in the package, a source checkout has it in docs
_BUILT = ROOT / "guide.md"
GUIDE = _BUILT if _BUILT.exists() else ROOT.parents[2] / "docs" / "window.md"

# Drawn by tools/icons.py
ICON = ICONS / "icon.png"
ICON_SMALL = ICONS / "icon_small.png"
ICON_MACOS = ICONS / "icon_macos.png"
ICON_WINDOWS = ICONS / "icon.ico"

# macOS wants a shape only, and colours it like the rest of the menu bar
_KIND = "_template" if sys.platform == "darwin" else ""
TRAY_CONNECTED = ICONS / f"tray_connected{_KIND}.png"
TRAY_IDLE = ICONS / f"tray_idle{_KIND}.png"

__all__ = [
    "FONTS",
    "GUIDE",
    "ICON",
    "ICONS",
    "ICON_MACOS",
    "ICON_SMALL",
    "ICON_WINDOWS",
    "ROOT",
    "TRAY_CONNECTED",
    "TRAY_IDLE",
    "tray_icon",
]


def tray_icon(*, connected: bool) -> Path:
    return TRAY_CONNECTED if connected else TRAY_IDLE
