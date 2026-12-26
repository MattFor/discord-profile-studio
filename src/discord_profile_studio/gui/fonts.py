import ctypes
import importlib
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from discord_profile_studio.assets import FONTS
from discord_profile_studio.core.logging import get
from discord_profile_studio.gui import language
from discord_profile_studio.storage import languages

BUNDLED = tuple(
    FONTS / name
    for name in ("StudioSans-Regular.ttf", "StudioSans-SemiBold.ttf", "StudioTitle-SemiBold.ttf")
)
# The ones that came with the language, which hold the bundled one too
OWN = [path for path in languages.font_files(language.picked()) if path.is_file()]
TEXT = f"Studio Sans {OWN[0].stem}" if len(OWN) > 1 else "Studio Sans"
STRONG = f"{TEXT} SemiBold"
TITLE = STRONG if len(OWN) > 1 else "Studio Title SemiBold"

FONTCONFIG = "FONTCONFIG_FILE"
# Only this program sees the fonts, and they go with it
PRIVATE_WINDOWS = 0x10
PRIVATE_MACOS = 1

log = get(__name__)


# Around the start of Tk and its first use of a font. A window without them has the system's font
@contextmanager
def bundled() -> Iterator[None]:
    if sys.platform == "win32":
        _add(_add_windows)
    elif sys.platform == "darwin":
        _add(_add_macos)
    elif FONTCONFIG not in os.environ:
        # Read once, when Tk starts. Programs that the studio starts must not get it
        os.environ[FONTCONFIG] = str(FONTS / "fonts.conf")

        try:
            yield
        finally:
            del os.environ[FONTCONFIG]

        return

    yield


def _add(add: Any) -> None:
    for path in (*BUNDLED, *OWN):
        try:
            added = add(str(path))
        except (AttributeError, ImportError, OSError) as e:
            log.info("no font %s: %s", path, e)
        else:
            if not added:
                log.info("no font %s", path)


def _add_windows(path: str) -> bool:
    gdi = cast("Any", ctypes).WinDLL("gdi32")
    return bool(gdi.AddFontResourceExW(ctypes.c_wchar_p(path), PRIVATE_WINDOWS, 0))


def _add_macos(path: str) -> bool:
    # By name, there is nothing to find on the other systems
    objc: Any = importlib.import_module("objc")
    foundation: Any = importlib.import_module("Foundation")
    text = ctypes.CDLL("/System/Library/Frameworks/CoreText.framework/CoreText")
    register = text.CTFontManagerRegisterFontsForURL
    register.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
    register.restype = ctypes.c_bool
    url = foundation.NSURL.fileURLWithPath_(path)
    return bool(register(objc.pyobjc_id(url), PRIVATE_MACOS, None))
