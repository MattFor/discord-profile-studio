import gc
import sys
import threading
import types
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pytest_mock import MockerFixture

from discord_profile_studio.assets import TRAY_CONNECTED, TRAY_IDLE
from discord_profile_studio.core.exceptions import TrayUnavailableError
from discord_profile_studio.tray.backends import factory
from discord_profile_studio.tray.backends.base import TrayBackend
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

WAIT = 5.0
BACKENDS = "discord_profile_studio.tray.backends"


def module(name: str, **members: object) -> types.ModuleType:
    made = types.ModuleType(name)
    vars(made).update(members)
    return made


class Ready(TrayBackend):
    name = "ready"
    works = True

    def available(self) -> bool:
        return self.works

    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None: ...

    def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None: ...

    def stop(self) -> None: ...


class Refusing(Ready):
    works = False


def session(monkeypatch: pytest.MonkeyPatch, platform: str) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("DISPLAY", ":none")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)


PLATFORMS = [
    ("linux", "linux", "LinuxTray"),
    ("win32", "windows", "WindowsTray"),
    ("darwin", "macos", "MacTray"),
]


@pytest.mark.parametrize(("platform", "name", "kind"), PLATFORMS)
def test_each_platform_gets_its_own_backend(
    monkeypatch: pytest.MonkeyPatch, platform: str, name: str, kind: str
):
    session(monkeypatch, platform)
    path = f"{BACKENDS}.{name}"
    monkeypatch.setitem(sys.modules, path, module(path, **{kind: Ready}))

    assert isinstance(factory.select(), Ready)

    monkeypatch.setitem(sys.modules, path, module(path, **{kind: Refusing}))

    with pytest.raises(TrayUnavailableError, match="reported itself as unavailable"):
        factory.select()


@pytest.mark.parametrize(("platform", "name", "kind"), PLATFORMS)
def test_a_missing_library_makes_the_tray_unavailable(
    monkeypatch: pytest.MonkeyPatch, platform: str, name: str, kind: str
):
    del kind
    session(monkeypatch, platform)
    monkeypatch.setitem(sys.modules, f"{BACKENDS}.{name}", None)

    with pytest.raises(TrayUnavailableError, match="could not be"):
        factory.select()


def test_linux_without_a_display_has_no_tray(monkeypatch: pytest.MonkeyPatch):
    session(monkeypatch, "linux")
    monkeypatch.delenv("DISPLAY")

    with pytest.raises(TrayUnavailableError, match="No graphical session"):
        factory.select()


def test_an_unknown_platform_has_no_tray(monkeypatch: pytest.MonkeyPatch):
    session(monkeypatch, "freebsd14")

    with pytest.raises(TrayUnavailableError, match="not supported on unknown"):
        factory.select()


# The menu of pystray with an icon that no desktop has to show
@pytest.fixture
def icons(monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture) -> list[Any]:
    mocker.patch.dict(sys.modules)

    for name in [name for name in sys.modules if name.startswith(("pystray", f"{BACKENDS}."))]:
        del sys.modules[name]

    monkeypatch.setenv("PYSTRAY_BACKEND", "dummy")
    pystray: Any = __import__("pystray")
    made: list[Any] = []

    class HiddenIcon:
        def __init__(self, _name: str, icon: Image.Image, title: str, menu: object) -> None:
            self.icon: Image.Image = icon
            self.title: str = title
            self.menu: object = menu
            self.shown: object = menu
            self.visible: bool = False
            self.stopped: threading.Event = threading.Event()
            made.append(self)

        def run(self, setup: Callable[[object], None]) -> None:
            setup(self)
            self.stopped.wait(WAIT)

        def update_menu(self) -> None:
            self.shown = self.menu

        def stop(self) -> None:
            self.stopped.set()

    monkeypatch.setattr(pystray, "Icon", HiddenIcon)
    return made


@pytest.fixture
def tray(icons: list[Any]) -> TrayBackend:
    assert icons == []
    from discord_profile_studio.tray.backends.linux import LinuxTray  # noqa: PLC0415

    return LinuxTray()


@pytest.fixture
def clicks() -> list[str]:
    return []


@pytest.fixture
def menu(clicks: list[str]) -> TrayMenu:
    more = [TrayMenuItem("Coding", lambda: clicks.append("coding"), checked=True)]
    return TrayMenu(
        [
            TrayMenuItem("Show", lambda: clicks.append("show"), default=True),
            TrayMenuItem(separator=True),
            TrayMenuItem("Favourites", submenu=more),
            TrayMenuItem("Offline", enabled=False),
            TrayMenuItem("Secret", visible=False),
            TrayMenuItem("Minimise", checked=False),
        ]
    )


@pytest.fixture
def running(tray: TrayBackend, menu: TrayMenu, icons: list[Any]) -> Iterator[Any]:
    # Windows of earlier tests must not be collected on the thread, Tcl can abort on that
    gc.collect()
    thread = threading.Thread(target=tray.run, args=(menu, TRAY_IDLE, "Idle"), daemon=True)
    thread.start()
    deadline = threading.Event()

    while not (icons and icons[0].visible) and thread.is_alive():
        deadline.wait(0.01)

    yield icons[0]
    tray.stop()
    thread.join(WAIT)
    assert not thread.is_alive()


def test_the_icon_shows_the_entries_of_the_menu(running: Any):
    show, separator, favourites, offline, minimise = running.shown

    assert [show.text, favourites.text, offline.text] == ["Show", "Favourites", "Offline"]
    assert show.default
    assert separator.text == "- - - -"
    assert [entry.checked for entry in favourites.submenu] == [True]
    assert (show.checked, minimise.checked) == (None, False)
    assert (show.enabled, offline.enabled) == (True, False)
    assert running.title == "Idle"


def test_a_click_on_an_entry_runs_its_action(running: Any, clicks: list[str]):
    show, _, favourites, *_ = running.shown

    show(running)
    next(iter(favourites.submenu))(running)

    assert clicks == ["show", "coding"]


def test_an_update_changes_the_icon_that_is_shown(tray: TrayBackend, running: Any):
    tray.update(TrayMenu([TrayMenuItem("Quit")]), TRAY_CONNECTED, "Connected")

    with Image.open(TRAY_CONNECTED) as connected:
        assert running.icon.tobytes() == connected.convert("RGBA").tobytes()

    assert running.title == "Connected"
    assert [entry.text for entry in running.shown] == ["Quit"]


def test_a_stopped_icon_takes_no_update(tray: TrayBackend, running: Any):
    tray.stop()
    tray.update(TrayMenu(), TRAY_CONNECTED, "Connected")

    assert running.title == "Idle"


# pystray waits for ever for a loop that has ended, which a second stop would ask
def test_a_stop_while_the_icon_starts_stops_it_once(
    tray: TrayBackend, icons: list[Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    stops: list[str] = []
    pystray: Any = sys.modules["pystray"]
    picture = tmp_path / "icon.png"
    Image.new("RGBA", (4, 4)).save(picture)

    class StartingIcon(pystray.Icon):
        def run(self, setup: Callable[[object], None]) -> None:
            tray.stop()
            super().run(setup)

        def stop(self) -> None:
            stops.append("stop")
            super().stop()

    monkeypatch.setattr(pystray, "Icon", StartingIcon)
    tray.run(TrayMenu([]), picture, "Studio")

    assert len(icons) == 1
    assert stops == ["stop"]

    # The next run is not stopped
    monkeypatch.setattr(StartingIcon, "run", lambda *_, **__: stops.append("run"))
    tray.run(TrayMenu([]), picture, "Studio")
    assert stops == ["stop", "run"]


def test_a_stop_before_the_run_cancels_only_that_run(
    tray: TrayBackend, menu: TrayMenu, icons: list[Any]
):
    tray.stop()
    tray.run(menu, TRAY_IDLE, "Cancelled")
    assert icons == []

    thread = threading.Thread(target=tray.run, args=(menu, TRAY_IDLE, "Shown"), daemon=True)
    thread.start()
    thread.join(0.2)
    tray.stop()
    thread.join(WAIT)

    assert [icon.title for icon in icons] == ["Shown"]


def test_the_linux_icon_leaves_notifications_to_the_desktop(tray: TrayBackend):
    assert not tray.notify("Title", "Text")
