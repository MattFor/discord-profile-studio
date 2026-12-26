import os
import sys
from pathlib import Path

import pytest

from discord_profile_studio.assets import FONTS
from discord_profile_studio.gui import fonts


def test_every_font_is_there_with_its_licence():
    for name in fonts.FILES:
        family = name.partition("-")[0]
        assert (FONTS / name).stat().st_size > 0
        assert "SIL Open Font License" in (FONTS / f"{family}-OFL.txt").read_text(encoding="utf-8")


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
