from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from discord_profile_studio.cli.commands import gui
from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.gui import layout
from discord_profile_studio.gui.layout import WindowLayout
from discord_profile_studio.storage import languages


class Computer:
    def __init__(self) -> None:
        self.settings = Settings()
        self.installed: list[str] = []
        self.started: list[list[str]] = []
        self.opened: int = 0
        self.failure: Exception | None = None

    def install(self, code: str, _: float) -> None:
        if self.failure is not None:
            raise self.failure

        self.installed.append(code)

    def run(self, *_: Any, **__: Any) -> bool:
        self.opened += 1
        return False


# New, and in Polish
@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Computer:
    made = Computer()
    monkeypatch.delenv(languages.VARIABLE)
    monkeypatch.setattr(languages, "of_system", lambda: "pl")
    monkeypatch.setattr(languages, "install", made.install)
    monkeypatch.setattr(config, "load", lambda: made.settings)
    monkeypatch.setattr(config, "save", lambda settings: setattr(made, "settings", settings))
    monkeypatch.setattr(gui, "window_file", lambda: tmp_path / "window.json")
    monkeypatch.setattr(gui, "lock_file", lambda: tmp_path / "lock")
    monkeypatch.setattr(gui, "window_command", lambda: ["studio"])
    monkeypatch.setattr(gui, "start", made.started.append)
    monkeypatch.setattr(gui, "_run", made.run)
    monkeypatch.setattr(gui, "FavouriteRepository", lambda _: SimpleNamespace(get=lambda _: None))
    return made


def launch(*, minimized: bool = False, tray: bool = True, first_launch: bool = False) -> None:
    gui.launch(None, minimized=minimized, tray=tray, first_launch=first_launch)


def test_a_new_studio_opens_in_the_language_of_the_system(computer: Computer):
    launch(minimized=True, tray=False)

    assert computer.installed == ["pl"]
    assert computer.settings.language == "pl"
    assert computer.started == [["studio", "--minimized", "--no-tray"]]
    assert not computer.opened

    # The one that was started
    launch()
    assert computer.opened == 1
    assert len(computer.started) == 1


def test_it_opens_in_english_without_the_file(computer: Computer):
    computer.failure = StorageError("no network")
    launch()

    assert computer.opened == 1
    assert computer.settings.language == ""


@pytest.mark.parametrize("system", ["en", None, "he"])
def test_nothing_is_downloaded_for_a_language_that_it_has_not(
    computer: Computer, monkeypatch: pytest.MonkeyPatch, system: str | None
):
    monkeypatch.setattr(languages, "of_system", lambda: system)
    monkeypatch.setattr(languages, "offered", lambda: {"en", "pl"})
    launch()

    assert computer.opened == 1
    assert computer.installed == []


def test_a_studio_that_was_in_use_keeps_its_language(computer: Computer, tmp_path: Path):
    layout.save(tmp_path / "window.json", WindowLayout(guided=True))
    launch()
    computer.settings.language = "en"
    (tmp_path / "window.json").unlink()
    launch()

    assert computer.opened == 2
    assert computer.installed == []


def test_a_simulated_first_launch_saves_no_language(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
):
    # Set back after the test
    monkeypatch.setenv(languages.VARIABLE, "")
    computer.settings.language = "en"
    launch(first_launch=True)

    assert computer.started == [["studio", "--first-launch"]]
    assert computer.settings.language == "en"
    assert languages.os.environ[languages.VARIABLE] == "pl"

    launch(first_launch=True)
    assert computer.opened == 1
