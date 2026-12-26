import sys
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from discord_profile_studio.assets import TRAY_CONNECTED, TRAY_IDLE
from discord_profile_studio.core.paths import APP_NAME
from discord_profile_studio.tray.backends.base import TrayBackend
from discord_profile_studio.tray.icon import TrayIcon
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

WAIT = 2.0
POLL = 0.01

pytestmark = pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")


class Call(NamedTuple):
    kind: str
    menu: TrayMenu | None = None
    path: Path | None = None
    tooltip: str = ""


class FakeBackend(TrayBackend):
    name = "fake"

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.started = threading.Event()
        self.released = threading.Event()

    def available(self) -> bool:
        return True

    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        self.calls.append(Call("run", menu, icon_path, tooltip))
        self.started.set()
        self.released.wait(timeout=WAIT)

    def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        self.calls.append(Call("update", menu, icon_path, tooltip))

    def stop(self) -> None:
        self.calls.append(Call("stop"))
        self.released.set()


class ExplodingBackend(FakeBackend):
    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        self.calls.append(Call("run", menu, icon_path, tooltip))
        self.started.set()
        msg = "backend died"
        raise RuntimeError(msg)


def labels(menu: TrayMenu | None) -> tuple[str, ...]:
    assert menu is not None

    return tuple(item.label for item in menu.items)


def kinds(backend: FakeBackend) -> list[str]:
    return [call.kind for call in backend.calls]


def updates(backend: FakeBackend) -> list[Call]:
    return [call for call in backend.calls if call.kind == "update"]


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture
def menu() -> TrayMenu:
    return TrayMenu(items=[TrayMenuItem(label="Show"), TrayMenuItem(label="Quit")])


@pytest.fixture
def icon(menu: TrayMenu, backend: FakeBackend):
    tray = TrayIcon(menu, backend)
    yield tray
    tray.stop()


def launch(icon: TrayIcon, backend: FakeBackend) -> None:
    backend.started.clear()
    icon.start()

    assert backend.started.wait(timeout=WAIT)


def settle(icon: TrayIcon) -> None:
    deadline = time.monotonic() + WAIT

    while icon.running and time.monotonic() < deadline:
        time.sleep(POLL)


def test_a_fresh_icon_is_not_running(icon: TrayIcon) -> None:
    assert icon.running is False


def test_start_marks_the_icon_as_running(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)

    assert icon.running is True


def test_start_hands_the_menu_to_the_backend(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)

    assert backend.calls[0].kind == "run"
    assert labels(backend.calls[0].menu) == ("Show", "Quit")


def test_start_uses_the_idle_icon_by_default(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)

    assert backend.calls[0].path == TRAY_IDLE


def test_start_defaults_the_tooltip_to_the_app_name(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)

    assert backend.calls[0].tooltip == APP_NAME


def test_start_is_idempotent(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.start()

    assert kinds(backend).count("run") == 1


def test_start_selects_a_backend_when_none_was_given(
    monkeypatch: pytest.MonkeyPatch, menu: TrayMenu, backend: FakeBackend
) -> None:
    monkeypatch.setattr("discord_profile_studio.tray.icon.select", lambda: backend)
    tray = TrayIcon(menu)

    try:
        launch(tray, backend)

        assert tray.backend is backend
    finally:
        tray.stop()


def test_start_keeps_an_explicit_backend(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)

    assert icon.backend is backend


def test_stop_clears_the_running_flag(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.stop()

    assert icon.running is False


def test_stop_tells_the_backend_to_stop(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.stop()

    assert "stop" in kinds(backend)


def test_stop_before_start_does_nothing(icon: TrayIcon, backend: FakeBackend) -> None:
    icon.stop()

    assert backend.calls == []


def test_stop_is_idempotent(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.stop()
    icon.stop()

    assert kinds(backend).count("stop") == 1


def test_the_icon_can_be_restarted(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.stop()
    backend.released.clear()
    launch(icon, backend)

    assert kinds(backend).count("run") == 2


def test_a_failing_backend_leaves_the_icon_stopped(menu: TrayMenu) -> None:
    backend = ExplodingBackend()
    tray = TrayIcon(menu, backend)
    launch(tray, backend)
    settle(tray)

    assert tray.running is False


def test_a_tooltip_set_before_start_reaches_the_backend(
    icon: TrayIcon, backend: FakeBackend
) -> None:
    icon.set_tooltip("waiting")
    launch(icon, backend)

    assert backend.calls[0].tooltip == "waiting"


def test_setting_a_tooltip_before_start_does_not_update(
    icon: TrayIcon, backend: FakeBackend
) -> None:
    icon.set_tooltip("waiting")

    assert backend.calls == []


def test_setting_a_new_tooltip_updates_the_backend(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.set_tooltip("connected")

    assert updates(backend)[-1].tooltip == "connected"


def test_setting_the_same_tooltip_is_ignored(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.set_tooltip("connected")
    icon.set_tooltip("connected")

    assert len(updates(backend)) == 1


def test_connecting_switches_to_the_connected_icon(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.set_state(connected=True)

    assert updates(backend)[-1].path == TRAY_CONNECTED


def test_disconnecting_switches_back_to_the_idle_icon(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.set_state(connected=True)
    icon.set_state(connected=False)

    assert updates(backend)[-1].path == TRAY_IDLE


def test_setting_the_same_state_is_ignored(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.set_state(connected=True)
    icon.set_state(connected=True)

    assert len(updates(backend)) == 1


def test_state_set_before_start_reaches_the_backend(icon: TrayIcon, backend: FakeBackend) -> None:
    icon.set_state(connected=True)
    launch(icon, backend)

    assert backend.calls[0].path == TRAY_CONNECTED


def test_without_a_callback_the_menu_is_passed_through(
    icon: TrayIcon, backend: FakeBackend, menu: TrayMenu
) -> None:
    launch(icon, backend)

    assert backend.calls[0].menu is menu


def test_on_activate_prepends_an_entry(icon: TrayIcon, backend: FakeBackend) -> None:
    icon.on_activate(lambda: None)
    launch(icon, backend)

    assert labels(backend.calls[0].menu) == (APP_NAME, "Show", "Quit")


def test_the_activate_entry_is_the_default_one(icon: TrayIcon, backend: FakeBackend) -> None:
    icon.on_activate(lambda: None)
    launch(icon, backend)
    composed = backend.calls[0].menu

    assert composed is not None
    assert composed.items[0].default is True


def test_the_activate_entry_is_hidden(icon: TrayIcon, backend: FakeBackend) -> None:
    icon.on_activate(lambda: None)
    launch(icon, backend)
    composed = backend.calls[0].menu

    assert composed is not None
    assert composed.items[0].visible is False


def test_the_activate_entry_runs_the_callback(icon: TrayIcon, backend: FakeBackend) -> None:
    seen: list[str] = []
    icon.on_activate(lambda: seen.append("clicked"))
    launch(icon, backend)
    composed = backend.calls[0].menu

    assert composed is not None
    action = composed.items[0].action

    assert action is not None
    action()

    assert seen == ["clicked"]


def test_composing_does_not_touch_the_original_menu(
    icon: TrayIcon, backend: FakeBackend, menu: TrayMenu
) -> None:
    icon.on_activate(lambda: None)
    launch(icon, backend)
    icon.set_tooltip("again")

    assert labels(menu) == ("Show", "Quit")


def test_on_activate_updates_a_running_icon(icon: TrayIcon, backend: FakeBackend) -> None:
    launch(icon, backend)
    icon.on_activate(lambda: None)

    assert labels(updates(backend)[-1].menu) == (APP_NAME, "Show", "Quit")


def test_stop_before_worker_enters_backend_skips_run_and_allows_restart(
    menu: TrayMenu, backend: FakeBackend
) -> None:
    gate = threading.Event()
    original = TrayIcon._run  # pyright: ignore[reportPrivateUsage]

    class DelayedIcon(TrayIcon):
        def _run(self, backend: TrayBackend, generation: int) -> None:
            gate.wait(timeout=WAIT)
            original(self, backend, generation)

    tray = DelayedIcon(menu, backend)
    tray.start()
    stopper = threading.Thread(target=tray.stop)
    stopper.start()
    time.sleep(0.05)
    gate.set()
    stopper.join(timeout=WAIT)

    assert not stopper.is_alive()
    assert tray.running is False
    assert backend.calls == []

    launch(tray, backend)
    tray.stop()
    assert kinds(backend) == ["run", "stop"]


def test_pystray_backend_stop_racing_startup_never_leaves_an_icon_running(
    menu: TrayMenu, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup_ready = threading.Event()
    allow_setup = threading.Event()
    stopped = threading.Event()

    class FakeMenu:
        SEPARATOR = object()

        def __init__(self, *_items: object) -> None:
            pass

    class FakeMenuItem:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

    class FakePystrayIcon:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.visible = False

        def run(self, setup: Callable[[Any], None] | None = None) -> None:
            setup_ready.set()
            allow_setup.wait(timeout=WAIT)
            if setup is not None:
                setup(self)
            stopped.wait(timeout=WAIT)

        def stop(self) -> None:
            stopped.set()

    fake_pystray: Any = types.ModuleType("pystray")
    fake_pystray.Icon = FakePystrayIcon
    fake_pystray.Menu = FakeMenu
    fake_pystray.MenuItem = FakeMenuItem
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray)
    monkeypatch.delitem(sys.modules, "discord_profile_studio.tray.backends._pystray", raising=False)

    from discord_profile_studio.tray.backends._pystray import PystrayBackend  # noqa: PLC0415

    class TestPystray(PystrayBackend):
        name = "test"

        def available(self) -> bool:
            return True

    backend = TestPystray()
    tray = TrayIcon(menu, backend)

    tray.start()
    assert setup_ready.wait(timeout=WAIT)
    stopper = threading.Thread(target=tray.stop)
    stopper.start()
    time.sleep(0.05)
    allow_setup.set()
    stopper.join(timeout=WAIT)

    assert not stopper.is_alive()
    assert stopped.is_set()
    assert tray.running is False


def test_start_waits_for_a_concurrent_stop_to_finish_before_restarting(menu: TrayMenu) -> None:
    first_started = threading.Event()
    stopping = threading.Event()
    finish_stop = threading.Event()
    second_started = threading.Event()
    second_stop = threading.Event()
    active_runs = 0
    max_concurrent = 0
    runs = 0

    class SlowStopBackend(TrayBackend):
        name = "slow"

        def available(self) -> bool:
            return True

        def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
            del menu, icon_path, tooltip
            nonlocal active_runs, max_concurrent, runs
            active_runs += 1
            max_concurrent = max(max_concurrent, active_runs)
            runs += 1
            if runs == 1:
                first_started.set()
                stopping.wait(timeout=WAIT)
                finish_stop.wait(timeout=WAIT)
            else:
                second_started.set()
                second_stop.wait(timeout=WAIT)
            active_runs -= 1

        def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
            del menu, icon_path, tooltip

        def stop(self) -> None:
            if runs <= 1:
                stopping.set()
            else:
                second_stop.set()

    tray = TrayIcon(menu, SlowStopBackend())
    tray.start()
    assert first_started.wait(timeout=WAIT)
    stopper = threading.Thread(target=tray.stop)
    stopper.start()
    assert stopping.wait(timeout=WAIT)

    restarter = threading.Thread(target=tray.start)
    restarter.start()
    time.sleep(0.05)
    assert not second_started.is_set()

    finish_stop.set()
    stopper.join(timeout=WAIT)
    restarter.join(timeout=WAIT)
    assert second_started.wait(timeout=WAIT)
    assert max_concurrent == 1
    tray.stop()


def test_start_refuses_to_overlap_after_a_timed_out_stop(
    menu: TrayMenu, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    release = threading.Event()
    runs = 0

    class StuckBackend(TrayBackend):
        name = "stuck"

        def available(self) -> bool:
            return True

        def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
            del menu, icon_path, tooltip
            nonlocal runs
            runs += 1
            started.set()
            release.wait(timeout=WAIT)

        def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
            del menu, icon_path, tooltip

        def stop(self) -> None:
            pass

    monkeypatch.setattr("discord_profile_studio.tray.icon.STOP_TIMEOUT", 0.05)
    tray = TrayIcon(menu, StuckBackend())
    tray.start()
    assert started.wait(timeout=WAIT)

    tray.stop()
    tray.start()
    assert runs == 1
    assert tray.running is False

    release.set()
    deadline = time.monotonic() + WAIT
    while tray._thread is not None and tray._thread.is_alive() and time.monotonic() < deadline:  # pyright: ignore[reportPrivateUsage]
        time.sleep(POLL)

    started.clear()
    tray.start()
    assert started.wait(timeout=WAIT)
    assert runs == 2
    release.set()
    tray.stop()


def test_the_windows_icon_cuts_a_notification_to_what_windows_takes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pystray: Any = types.ModuleType("pystray")
    fake_pystray.Menu = fake_pystray.MenuItem = object
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray)
    monkeypatch.delitem(sys.modules, "discord_profile_studio.tray.backends._pystray", raising=False)
    monkeypatch.delitem(sys.modules, "discord_profile_studio.tray.backends.windows", raising=False)

    from discord_profile_studio.tray.backends.windows import WindowsTray  # noqa: PLC0415

    shown: list[tuple[str, str]] = []
    backend: Any = WindowsTray()

    assert not backend.notify("Title", "No icon yet")

    backend._icon = types.SimpleNamespace(
        notify=lambda message, title: shown.append((title, message))
    )

    assert backend.notify("T" * 100, "m" * 300)
    assert shown == [("T" * 63, "m" * 255)]


def test_an_icon_that_does_not_run_shows_no_notification(
    menu: TrayMenu, backend: FakeBackend
) -> None:
    assert not TrayIcon(menu, backend).notify("Title", "Text")
