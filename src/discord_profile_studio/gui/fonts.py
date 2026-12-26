import ctypes
import importlib
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from discord_profile_studio.assets import FONTS
from discord_profile_studio.core.logging import get

TEXT = "Barlow"
STRONG = "Barlow SemiBold"
TITLE = "Chakra Petch SemiBold"
# The family that holds the title font where a weight is no family of its own
TITLE_FAMILY = "Chakra Petch"
FILES = ("Barlow-Regular.ttf", "Barlow-SemiBold.ttf", "ChakraPetch-SemiBold.ttf")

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
    for name in FILES:
        try:
            added = add(str(FONTS / name))
        except (AttributeError, ImportError, OSError) as e:
            log.info("no font %s: %s", name, e)
        else:
            if not added:
                log.info("no font %s", name)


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
