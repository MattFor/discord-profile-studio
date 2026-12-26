import ctypes
import json
import locale
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import Any, cast

import httpx

from discord_profile_studio import __version__
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import data_dir, write_private

ENGLISH = "en"
# The files are not part of the package: the window gets the one that was picked
ADDRESS = "https://dps.mattfor.com/languages"
TIMEOUT = 15.0
# For a font of 3 MB on a slow line
SECONDS = 90.0
MAX_BYTES = 8 * 1024 * 1024
# Wins over the settings, for tests and pictures
VARIABLE = "DPS_LANGUAGE"


log = get(__name__)


@dataclass(frozen=True, slots=True)
class Language:
    code: str
    # Its own name for itself
    name: str
    english: str


LANGUAGES = {
    code: Language(code, name, english)
    for code, name, english in (
        ("en", "English", "English"),
        ("ar", "العربية", "Arabic"),
        ("az", "Azərbaycanca", "Azerbaijani"),
        ("be", "Беларуская", "Belarusian"),
        ("bg", "Български", "Bulgarian"),
        ("bn", "বাংলা", "Bengali"),
        ("bs", "Bosanski", "Bosnian"),
        ("ca", "Català", "Catalan"),
        ("cs", "Čeština", "Czech"),
        ("cy", "Cymraeg", "Welsh"),
        ("da", "Dansk", "Danish"),
        ("de", "Deutsch", "German"),
        ("de-CH", "Deutsch (Schweiz)", "German (Switzerland)"),
        ("el", "Ελληνικά", "Greek"),
        ("es", "Español", "Spanish"),
        ("et", "Eesti", "Estonian"),
        ("fa", "فارسی", "Persian"),
        ("fi", "Suomi", "Finnish"),
        ("fil", "Filipino", "Filipino"),
        ("fr", "Français", "French"),
        ("gl", "Galego", "Galician"),
        ("he", "עברית", "Hebrew"),
        ("hi", "हिन्दी", "Hindi"),
        ("hr", "Hrvatski", "Croatian"),
        ("hu", "Magyar", "Hungarian"),
        ("hy", "Հայերեն", "Armenian"),
        ("id", "Bahasa Indonesia", "Indonesian"),
        ("is", "Íslenska", "Icelandic"),
        ("it", "Italiano", "Italian"),
        ("ja", "日本語", "Japanese"),
        ("ka", "ქართული", "Georgian"),
        ("kk", "Қазақша", "Kazakh"),
        ("kn", "ಕನ್ನಡ", "Kannada"),
        ("ko", "한국어", "Korean"),
        ("ku", "Kurdî", "Kurdish"),
        ("lo", "ລາວ", "Lao"),
        ("lt", "Lietuvių", "Lithuanian"),
        ("lv", "Latviešu", "Latvian"),
        ("mk", "Македонски", "Macedonian"),
        ("ml", "മലയാളം", "Malayalam"),
        ("mn", "Монгол", "Mongolian"),
        ("ms", "Bahasa Melayu", "Malay"),
        ("my", "မြန်မာ", "Burmese"),
        ("nl", "Nederlands", "Dutch"),
        ("no", "Norsk", "Norwegian"),
        ("pa", "ਪੰਜਾਬੀ", "Punjabi"),
        ("pl", "Polski", "Polish"),
        ("pt", "Português", "Portuguese"),
        ("pt-BR", "Português (Brasil)", "Portuguese (Brazil)"),
        ("ro", "Română", "Romanian"),
        ("ru", "Русский", "Russian"),
        ("sk", "Slovenčina", "Slovak"),
        ("sl", "Slovenščina", "Slovenian"),
        ("sr", "Српски", "Serbian"),
        ("sv", "Svenska", "Swedish"),
        ("ta", "தமிழ்", "Tamil"),
        ("th", "ไทย", "Thai"),
        ("tr", "Türkçe", "Turkish"),
        ("uk", "Українська", "Ukrainian"),
        ("ur", "اردو", "Urdu"),
        ("vi", "Tiếng Việt", "Vietnamese"),
        ("zh-Hans", "简体中文", "Chinese (Simplified)"),
        ("zh-Hant", "繁體中文", "Chinese (Traditional)"),
    )
}


# Scripts that run from right to left or join their letters. Tk on X11 only puts one letter after
# the other, which nobody can read
SHAPED = frozenset({"ar", "bn", "fa", "he", "hi", "kn", "ml", "my", "pa", "ta", "ur"})


# The languages whose script is not in the bundled fonts, and the name of the font that has it
FONTS = {
    **{code: code for code in ("ar", "bn", "hi", "ja", "kn", "ko", "ml", "my", "pa", "ta")},
    "zh-Hans": "zh-Hans",
    "zh-Hant": "zh-Hant",
    "fa": "ar",
    "ur": "ar",
}
# What every TrueType file begins with
TRUETYPE = b"\0\1\0\0"


# The names in braces, None for a text that format() cannot read
def fields(text: str) -> set[str] | None:
    try:
        return {name for _, name, _, _ in Formatter().parse(text) if name is not None}
    except ValueError:
        return None


# A file comes from the network, so a text that asks format() for other values than the English one
# is left out
def checked(texts: object) -> dict[str, str]:
    if not isinstance(texts, dict):
        msg = "the language file holds no texts"
        raise StorageError(msg)

    return {
        text: translated
        for text, translated in cast("dict[str, Any]", texts).items()
        if isinstance(translated, str) and translated and fields(translated) == fields(text)
    }


def path_of(code: str) -> Path:
    return data_dir() / "languages" / f"{code}.json"


def installed(code: str) -> bool:
    return code == ENGLISH or path_of(code).is_file()


# The regular font of a language and the strong one
def font_files(code: str) -> list[Path]:
    name = FONTS.get(code)
    folder = data_dir() / "languages" / "fonts"
    return [] if name is None else [folder / f"{name}.ttf", folder / f"{name}-strong.ttf"]


def _read(code: str) -> dict[str, Any]:
    try:
        found: Any = json.loads(path_of(code).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        msg = f"cannot read the language file {path_of(code)}: {e}"
        raise StorageError(msg) from e

    if not isinstance(found, dict):
        msg = f"the language file {path_of(code)} is malformed"
        raise StorageError(msg)

    return cast("dict[str, Any]", found)


# No texts for English and for a language that is not installed
def load(code: str) -> dict[str, str]:
    if code == ENGLISH or code not in LANGUAGES or not installed(code):
        return {}

    return checked(_read(code).get("texts"))


# A newer studio has new texts, and a font can have failed
def outdated(code: str) -> bool:
    return (
        code != ENGLISH
        and code in LANGUAGES
        and (
            not installed(code)
            or _read(code).get("studio") != __version__
            or not all(path.is_file() for path in font_files(code))
        )
    )


# seconds is the most that one file takes
def _get(address: str, seconds: float) -> bytes:
    data = bytearray()
    deadline = time.monotonic() + seconds

    try:
        with httpx.stream("GET", address, timeout=min(seconds, TIMEOUT)) as response:
            response.raise_for_status()

            for chunk in response.iter_bytes():
                data += chunk

                if len(data) > MAX_BYTES or time.monotonic() > deadline:
                    msg = f"{address} is too large or too slow"
                    raise StorageError(msg)
    except httpx.HTTPError as e:
        msg = f"cannot get {address}: {e}"
        raise StorageError(msg) from e

    return bytes(data)


def _font(name: str, seconds: float) -> bytes:
    data = _get(f"{ADDRESS}/fonts/{name}", seconds)

    if not data.startswith(TRUETYPE):
        msg = f"{name} is no font"
        raise StorageError(msg)

    return data


def _store(path: Path, data: str | bytes) -> None:
    try:
        write_private(path, data)
    except OSError as e:
        msg = f"cannot write {path}: {e}"
        raise StorageError(msg) from e


# The texts, and the font where the bundled one lacks the script. The window works without the
# font, so a failure there is no error, and the next start tries again
def install(code: str, seconds: float = SECONDS) -> None:
    address = f"{ADDRESS}/{LANGUAGES[code].code}.json"

    try:
        texts = checked(json.loads(_get(address, seconds)).get("texts"))
    except (ValueError, AttributeError) as e:
        msg = f"the language file at {address} is malformed: {e}"
        raise StorageError(msg) from e

    try:
        for path in font_files(code):
            if path.is_file():
                continue

            _store(path, _font(path.name, seconds))
    except StorageError as e:
        log.warning("the language has the font of the system: %s", e)

    stored = json.dumps({"studio": __version__, "texts": texts}, ensure_ascii=False)
    _store(path_of(code), stored)


# The ones that the window can draw. Tk on X11 joins no letters and writes only from left to right
def offered() -> dict[str, Language]:
    whole = sys.platform in {"win32", "darwin"}
    return {code: found for code, found in LANGUAGES.items() if whole or code not in SHAPED}


# The language that the system shows, None when there is none for it
def of_system() -> str | None:
    if sys.platform == "win32":
        # The locale is the one of the region, which can be another
        shown = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return match(locale.windows_locale.get(shown, ""))

    if sys.platform == "darwin":
        return match(_apple())

    names = (os.environ.get(name) for name in ("LC_ALL", "LC_MESSAGES", "LANG"))
    found = next(filter(None, names), "")
    first = os.environ.get("LANGUAGE", "").partition(":")[0]

    # As gettext does: LANGUAGE counts only beside a real locale
    return match(first if first and found not in {"", "C", "C.UTF-8", "POSIX"} else found)


# A program from the Dock has no LANG
def _apple() -> str:
    try:
        done = subprocess.run(
            ["/usr/bin/defaults", "read", "-g", "AppleLanguages"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""

    first = re.search(r"[A-Za-z][\w-]+", done.stdout)
    return first[0] if first else ""


SCRIPTS = {"zh-tw": "zh-Hant", "zh-hk": "zh-Hant", "zh-mo": "zh-Hant", "zh": "zh-Hans"}
NAMES = {"nb": "no", "nn": "no", "tl": "fil", "iw": "he", "in": "id"}


# pl_PL.UTF-8, pt-BR, zh_TW, zh-Hant-TW
def match(name: str) -> str | None:
    name = name.partition(".")[0].partition("@")[0].replace("_", "-").lower()
    known = {**SCRIPTS, **NAMES, **{code.lower(): code for code in LANGUAGES}}

    while name and name not in known:
        name = name.rpartition("-")[0]

    return known.get(name)
