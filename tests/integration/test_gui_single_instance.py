import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from tkinter import TclError
from typing import Any

import pytest
from pytest_mock import MockerFixture
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import gui as gui_cli
from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.gui.app import Application
from discord_profile_studio.models import Favourite
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system.single_instance import Message, SingleInstance

pytestmark = pytest.mark.posix

runner = CliRunner()


def offline() -> BackgroundPresence:
    def start(name: str) -> Any:
        msg = f"a test must not start a presence for {name!r}"
        raise AssertionError(msg)

    return BackgroundPresence(ask=lambda _: None, start=start)


# Nothing reaches the real settings, window layout, presence or notifications
@pytest.fixture(autouse=True)
def isolated(
    store: Path,
    favourite: Favourite,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gui_cli, "favourites_file", lambda: store)
    monkeypatch.setattr(gui_cli, "window_file", lambda: tmp_path / "window.json")
    monkeypatch.setattr(gui_cli, "BackgroundPresence", offline)
    monkeypatch.setattr(gui_cli.notifications, "notify", lambda *_: False)
    monkeypatch.setattr(config, "load", Settings)
    monkeypatch.setattr(config, "save", lambda _: None)
    FavouriteRepository(store).add(favourite)


@pytest.fixture
def lock(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    # macOS caps unix socket paths near 104 bytes and its pytest tmp_path is longer
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        path = Path(directory) / "dps.lock"
        monkeypatch.setattr(gui_cli, "lock_file", lambda: path)
        yield path


@pytest.fixture
def running(lock: Path) -> Iterator[SingleInstance]:
    guard = SingleInstance(lock)
    assert guard.acquire()
    yield guard
    guard.release()


# The running window's poll, on a thread of its own
@pytest.fixture
def taken(running: SingleInstance) -> Iterator[list[Message]]:
    messages: list[Message] = []
    stop = threading.Event()

    def take() -> None:
        while not stop.wait(0.01):
            messages.extend(running.take_all())

    taker = threading.Thread(target=take, daemon=True)
    taker.start()
    yield messages
    stop.set()
    taker.join()


@pytest.fixture
def window(mocker: MockerFixture, lock: Path) -> Any:
    assert lock
    return mocker.patch.object(gui_cli, "Application")


def second_launch(mocker: MockerFixture, *args: str) -> Result:
    window = mocker.patch.object(gui_cli, "Application")
    result = runner.invoke(app, ["gui", *args])
    window.assert_not_called()
    return result


@pytest.mark.parametrize("name", ["Coding", None])
def test_a_second_launch_hands_off_and_exits(
    taken: list[Message],
    mocker: MockerFixture,
    name: str | None,
):
    result = second_launch(mocker, *(["--favourite", name] if name else []))

    assert result.exit_code == 0, result.output
    assert "already running" in result.output
    assert taken == [{"favourite": name}]


def test_a_second_launch_reports_an_unknown_favourite(
    running: SingleInstance,
    mocker: MockerFixture,
):
    result = second_launch(mocker, "--favourite", "Nope")

    assert result.exit_code == 1
    assert "no favourite named 'Nope'" in result.output
    assert running.requests.empty()


def test_a_second_launch_fails_when_the_running_one_does_not_answer(
    running: SingleInstance,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(gui_cli, "HANDOFF_SECONDS", 0.3)
    running.key_path.write_bytes(b"stale")

    result = second_launch(mocker)

    assert result.exit_code == 1
    assert "did not answer" in result.output


def test_a_launch_racing_a_quitting_instance_opens_the_window(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    # The lock is still held, then gone before the hand-off connects
    monkeypatch.setattr(SingleInstance, "acquire", mocker.Mock(side_effect=[False, True]))
    monkeypatch.setattr(SingleInstance, "notify_existing", lambda *_: False)
    monkeypatch.setattr(SingleInstance, "release", lambda _: None)
    window = mocker.patch.object(gui_cli, "Application")

    result = runner.invoke(app, ["gui", "--no-tray"])

    assert result.exit_code == 0, result.output
    window.assert_called_once()


def test_an_unusable_runtime_dir_still_opens_the_window(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(SingleInstance, "acquire", mocker.Mock(side_effect=PermissionError))
    window = mocker.patch.object(gui_cli, "Application")

    result = runner.invoke(app, ["gui", "--no-tray"])

    assert result.exit_code == 0, result.output
    window.assert_called_once()


def test_a_window_that_cannot_open_fails_cleanly_and_frees_the_lock(
    window: Any,
    lock: Path,
):
    window.side_effect = TclError("couldn't connect to display")

    result = runner.invoke(app, ["gui", "--no-tray"])

    assert result.exit_code == 1
    assert "could not open the window" in result.output

    with SingleInstance(lock) as guard:
        assert guard.acquired


def test_the_lock_is_freed_when_the_window_crashes(window: Any, lock: Path):
    window.return_value.mainloop.side_effect = RuntimeError("boom")

    result = runner.invoke(app, ["gui", "--no-tray"])

    assert isinstance(result.exception, RuntimeError)

    with SingleInstance(lock) as guard:
        assert guard.acquired


def test_the_window_gets_the_real_presence_layout_and_notifier(window: Any, tmp_path: Path):
    result = runner.invoke(app, ["gui", "--no-tray"])

    assert result.exit_code == 0, result.output
    _, kwargs = window.call_args
    assert kwargs["layout_file"] == tmp_path / "window.json"
    assert kwargs["notify"] is gui_cli.notifications.notify
    controller = window.call_args.args[1]
    assert controller.presence is not None


def test_a_broken_tray_falls_back_to_a_window_without_one(
    window: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    def broken(*_: object, **__: object) -> Any:
        msg = "no tray here"
        raise RuntimeError(msg)

    monkeypatch.setattr(gui_cli, "_create_tray_icon", broken)

    result = runner.invoke(app, ["gui", "--minimized"])

    assert result.exit_code == 0, result.output
    root = window.return_value
    # Without a tray a hidden window could not be brought back, so it is only iconified
    root.iconify.assert_called_once()
    root.withdraw.assert_not_called()


def test_minimized_with_a_tray_hides_the_window(window: Any, monkeypatch: pytest.MonkeyPatch):
    icon = threading.Event()
    tray = type("Tray", (), {"run": lambda _: icon.set(), "stop": lambda _: None})()
    monkeypatch.setattr(gui_cli, "_create_tray_icon", lambda *_, **__: tray)

    result = runner.invoke(app, ["gui", "--minimized"])

    assert result.exit_code == 0, result.output
    assert icon.wait(2)
    window.return_value.withdraw.assert_called_once()


@pytest.mark.gui
def test_the_running_window_shows_itself_and_loads_the_requested_favourite(
    lock: Path, monkeypatch: pytest.MonkeyPatch
):
    seen: dict[str, object] = {}

    def drive(root: Application) -> None:
        root.withdraw()  # As if hidden to the tray
        sent: list[bool] = []
        # From another thread, the running window acks on its own Tk thread
        sender = threading.Thread(
            target=lambda: sent.append(
                SingleInstance(lock).notify_existing({"favourite": "Coding"})
            )
        )
        sender.start()
        deadline = time.monotonic() + 5

        while (sender.is_alive() or root.state() != "normal") and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)

        root.editor.write()  # Empty widgets unless the editor read the favourite
        seen["sent"] = sent
        seen["state"] = root.state()
        seen["loaded"] = root.state_store.current.name
        seen["widgets"] = [widget.name for widget in root.state_store.current.widgets]
        root.destroy()

    monkeypatch.setattr(Application, "mainloop", drive)

    result = runner.invoke(app, ["gui", "--no-tray"])

    if "could not open the window" in result.output:
        pytest.skip("no display server available")

    assert result.exit_code == 0, result.exception
    assert seen == {"sent": [True], "state": "normal", "loaded": "Coding", "widgets": ["Stats"]}

    with SingleInstance(lock) as guard:  # Released on quit
        assert guard.acquired
