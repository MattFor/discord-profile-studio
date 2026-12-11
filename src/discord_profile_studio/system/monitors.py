import re
import shutil
import subprocess
import sys
from typing import Any, Final

from discord_profile_studio.system.platform import is_linux, is_windows

TIMEOUT: Final[float] = 2.0

_XRANDR_MONITOR: Final[re.Pattern[str]] = re.compile(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)")

# Left, top, right, bottom in virtual desktop coordinates
type Rect = tuple[int, int, int, int]


def _windows() -> list[Rect]:
    if sys.platform != "win32":
        return []

    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    rects: list[Rect] = []
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def collect(_monitor: object, _hdc: object, rect: Any, _data: object) -> bool:
        area = rect.contents
        rects.append((int(area.left), int(area.top), int(area.right), int(area.bottom)))
        return True

    enum_monitors = ctypes.windll.user32.EnumDisplayMonitors
    enum_monitors.argtypes = [wintypes.HDC, ctypes.c_void_p, callback_type, wintypes.LPARAM]
    enum_monitors.restype = wintypes.BOOL
    enum_monitors(None, None, callback_type(collect), 0)
    return rects


def _x11() -> list[Rect]:
    xrandr = shutil.which("xrandr")

    if xrandr is None:
        return []

    try:
        result = subprocess.run(  # noqa: S603
            [xrandr, "--listmonitors"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    if result.returncode != 0:
        return []

    rects: list[Rect] = []

    for match in _XRANDR_MONITOR.finditer(result.stdout):
        width, height, x, y = map(int, match.groups())
        rects.append((x, y, x + width, y + height))

    return rects


# Empty when the monitors are unknown, callers pick their own fallback
def connected() -> list[Rect]:
    if is_windows():
        return _windows()

    if is_linux():
        return _x11()

    return []
