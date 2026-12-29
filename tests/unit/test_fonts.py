import json
import os
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from discord_profile_studio.assets import FONTS
from discord_profile_studio.gui import fonts
from discord_profile_studio.storage import languages

LANGUAGES = Path(__file__).parents[2] / "languages"


def test_every_font_is_there_with_its_licence():
    assert all(path.stat().st_size > 0 for path in fonts.BUNDLED)
    licence = (FONTS / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License" in licence
    assert all(name in licence for name in ("Barlow", "Chakra Petch", "Plex", "Noto", "Source"))


def _drawn(font: ImageFont.FreeTypeFont, char: str) -> bytes:
    image = Image.new("L", (40, 40))
    ImageDraw.Draw(image).text((10, 10), char, 255, font)
    return image.tobytes()


# A character without a glyph looks like one that no font has
def test_the_bundled_fonts_have_the_letters_of_every_language():
    own = [ImageFont.truetype(path, 20) for path in fonts.BUNDLED]
    missing = [_drawn(font, "\uffff") for font in own]

    for code in languages.LANGUAGES.keys() - languages.FONTS.keys() - {languages.ENGLISH}:
        held = json.loads((LANGUAGES / f"{code}.json").read_text(encoding="utf-8"))
        letters = {char for text in held["texts"].values() for char in text if char.isalpha()}

        for font, none in zip(own, missing, strict=True):
            lost = [char for char in sorted(letters) if _drawn(font, char) == none]
            assert not lost, f"{code}: {lost}"


@pytest.mark.skipif(sys.platform in {"win32", "darwin"}, reason="fontconfig is for X11")
def test_fontconfig_reads_the_fonts_only_while_tk_starts(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(fonts.FONTCONFIG, raising=False)

    with fonts.bundled():
        assert Path(os.environ[fonts.FONTCONFIG]) == FONTS / "fonts.conf"

    assert fonts.FONTCONFIG not in os.environ


@pytest.mark.skipif(sys.platform in {"win32", "darwin"}, reason="fontconfig is for X11")
def test_a_fontconfig_file_of_the_user_stays(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(fonts.FONTCONFIG, "/etc/mine.conf")

    with fonts.bundled():
        assert os.environ[fonts.FONTCONFIG] == "/etc/mine.conf"

    assert os.environ[fonts.FONTCONFIG] == "/etc/mine.conf"


@pytest.mark.parametrize("problem", [OSError("no library"), ImportError("no module")])
def test_a_font_that_does_not_load_stops_nothing(
    monkeypatch: pytest.MonkeyPatch, problem: Exception
):
    def fail(_: str) -> bool:
        raise problem

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(fonts, "_add_windows", fail)

    with fonts.bundled():
        pass
