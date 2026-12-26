import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from tkinter import TclError
from typing import Any
from unittest.mock import call

import pytest
from pytest_mock import MockerFixture
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import gui as gui_cli
from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import ConfigError, TrayUnavailableError
from discord_profile_studio.gui import motion, tray_bridge
from discord_profile_studio.gui.app import Application
from discord_profile_studio.models import Favourite
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system.single_instance import Message, SingleInstance
from discord_profile_studio.tray.icon import TrayIcon
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

runner = CliRunner()


def offline() -> BackgroundPresence:
    def start(name: str) -> Any:
        msg = f"a test must not start a presence for {name!r}"
        raise AssertionError(msg)

    return BackgroundPresence(ask=lambda _: None, start=start)


@pytest.fixture(autouse=True)
def isolated(
    store: Path,
    favourite: Favourite,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gui_cli, "favourites_file", lambda: store)
    monkeypatch.setattr(gui_cli, "window_file", lambda: tmp_path / "window.json")
    monkeypatch.setattr(gui_cli, "draft_file", lambda: tmp_path / "draft.json")
    monkeypatch.setattr(gui_cli, "reduced", lambda: False)
    monkeypatch.setattr(gui_cli, "BackgroundPresence", offline)
    monkeypatch.setattr(gui_cli.notifications, "notify", lambda *_: False)
    monkeypatch.setattr(config, "load", Settings)
    monkeypatch.setattr(config, "save", lambda _: None)
    FavouriteRepository(store).add(favourite)


@pytest.fixture
def lock(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = sock_dir / "dps.lock"
    monkeypatch.setattr(gui_cli, "lock_file", lambda: path)
    return path


@pytest.fixture
def running(lock: Path) -> Iterator[SingleInstance]:
    guard = SingleInstance(lock)
    assert guard.acquire()
    yield guard
    guard.release()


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


def test_create_tray_icon_builds_a_tray_icon_instance():
    menu = TrayMenu(items=[TrayMenuItem(label="Show", default=True)])

    icon = gui_cli.create_tray_icon(menu, favourite="Coding")

    assert isinstance(icon, TrayIcon)
    assert icon.menu is menu


def test_a_broken_tray_falls_back_to_a_window_without_one(
    window: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    def broken(*_: object, **__: object) -> Any:
        msg = "no tray here"
        raise TrayUnavailableError(msg)

    monkeypatch.setattr(gui_cli, "create_tray_icon", broken)

    result = runner.invoke(app, ["gui", "--minimized"])

    assert result.exit_code == 0, result.output
    root = window.return_value
    root.iconify.assert_called_once()
    root.withdraw.assert_not_called()


def test_minimized_with_a_tray_hides_the_window_and_quitting_stops_tray(
    window: Any,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    tray = mocker.Mock(spec=TrayIcon)
    tray.running = True
    monkeypatch.setattr(gui_cli, "create_tray_icon", lambda *_, **__: tray)

    def quit_during_mainloop() -> None:
        window.return_value.on_quit()

    window.return_value.mainloop.side_effect = quit_during_mainloop

    result = runner.invoke(app, ["gui", "--minimized"])

    assert result.exit_code == 0, result.output
    tray.start.assert_called_once()
    tray.stop.assert_called_once()
    window.return_value.withdraw.assert_called_once()
    window.return_value.destroy.assert_called_once()


def test_a_tray_that_dies_after_start_reveals_the_window_and_quits_on_close(
    window: Any,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    tray = mocker.Mock(spec=TrayIcon)
    tray.running = True
    monkeypatch.setattr(gui_cli, "create_tray_icon", lambda *_, **__: tray)
    root = window.return_value
    root.state.return_value = "withdrawn"

    def drive() -> None:
        on_close = next(
            call.args[1]
            for call in root.protocol.call_args_list
            if call.args[0] == "WM_DELETE_WINDOW"
        )
        poll = root.after.call_args.args[1]
        tray.running = False
        poll()
        on_close()

    root.mainloop.side_effect = drive

    result = runner.invoke(app, ["gui", "--minimized"])

    assert result.exit_code == 0, result.output
    root.reveal.assert_called_once()
    root.request_quit.assert_called_once()
    root.hide.assert_not_called()


@pytest.fixture
def live_tray(mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch) -> Any:
    tray = mocker.Mock(spec=TrayIcon)
    tray.running = True
    monkeypatch.setattr(gui_cli, "create_tray_icon", lambda *_, **__: tray)
    return tray


@pytest.mark.parametrize("supported", [True, False])
def test_the_tray_icon_notifies_where_the_system_has_no_command_for_it(
    window: Any, live_tray: Any, monkeypatch: pytest.MonkeyPatch, *, supported: bool
):
    monkeypatch.setattr(gui_cli.notifications, "supported", lambda: supported)

    result = runner.invoke(app, ["gui"])

    assert result.exit_code == 0, result.output
    assert (window.return_value.notify is live_tray.notify) is not supported


def test_the_start_minimized_setting_hides_the_window(
    window: Any, live_tray: Any, monkeypatch: pytest.MonkeyPatch
):
    assert live_tray.running
    monkeypatch.setattr(config, "load", lambda: Settings(start_minimized=True))

    result = runner.invoke(app, ["gui"])

    assert result.exit_code == 0, result.output
    window.return_value.withdraw.assert_called_once()


@pytest.mark.parametrize(
    ("settings", "called"),
    [(Settings(close_to_tray=True), "hide"), (Settings(close_to_tray=False), "request_quit")],
)
def test_closing_the_window_with_a_live_tray_follows_the_close_to_tray_setting(
    window: Any,
    live_tray: Any,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    called: str,
):
    assert live_tray.running
    monkeypatch.setattr(config, "load", lambda: settings)
    root = window.return_value

    def close() -> None:
        on_close = next(
            call.args[1]
            for call in root.protocol.call_args_list
            if call.args[0] == "WM_DELETE_WINDOW"
        )
        on_close()

    root.mainloop.side_effect = close

    result = runner.invoke(app, ["gui"])

    assert result.exit_code == 0, result.output
    assert [name for name in ("hide", "request_quit") if getattr(root, name).called] == [called]


def test_unreadable_settings_still_close_to_the_tray(
    window: Any,
    live_tray: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    assert live_tray.running

    def broken() -> Settings:
        msg = "bad settings"
        raise ConfigError(msg)

    monkeypatch.setattr(config, "load", broken)
    root = window.return_value

    def close() -> None:
        root.protocol.call_args.args[1]()

    root.mainloop.side_effect = close

    result = runner.invoke(app, ["gui"])

    assert result.exit_code == 0, result.output
    root.hide.assert_called_once_with()
    root.request_quit.assert_not_called()


class ClickableTray:
    def __init__(self, menu: TrayMenu) -> None:
        self.actions = {item.label: item.action for item in menu.items if not item.separator}
        self.running = False
        self.clicks_while_stopping: list[str] = []
        self.blocked: list[str] = []

    def set_tooltip(self, text: str) -> None:
        pass

    def set_state(self, *, connected: bool) -> None:
        pass

    def notify(self, title: str, message: str) -> bool:
        return bool(title and message)

    def on_popup(self, callback: object) -> None:
        pass

    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False

        for label in self.clicks_while_stopping:
            self.click(label)

    def click(self, label: str) -> None:
        action = self.actions[label]
        assert action is not None
        thread = threading.Thread(target=action, daemon=True)
        thread.start()
        thread.join(2)

        if thread.is_alive():
            self.blocked.append(label)


@pytest.fixture
def clickable(monkeypatch: pytest.MonkeyPatch) -> list[ClickableTray]:
    trays: list[ClickableTray] = []

    def build(menu: TrayMenu) -> ClickableTray:
        trays.append(ClickableTray(menu))
        return trays[-1]

    monkeypatch.setattr(gui_cli, "TrayIcon", build)
    return trays


def drive_window(root: Any, drive: Callable[[Callable[[], None]], None]) -> None:
    root.mainloop.side_effect = lambda: drive(root.after.call_args.args[1])
    result = runner.invoke(app, ["gui"])
    assert result.exit_code == 0, result.exception


@pytest.mark.parametrize(
    ("label", "method"),
    [("Show", "reveal"), ("Start/stop presence", "stop_presence"), ("Quit", "request_quit")],
)
def test_a_tray_click_makes_no_tk_call_until_the_window_polls(
    window: Any,
    clickable: list[ClickableTray],
    label: str,
    method: str,
):
    root = window.return_value

    def drive(poll: Callable[[], None]) -> None:
        root.reset_mock()
        root.presence_busy = False
        clickable[0].click(label)
        assert root.mock_calls == []
        poll()
        getattr(root, method).assert_called_once_with()

    drive_window(root, drive)


def test_a_failing_tray_action_keeps_polling_and_later_actions(
    window: Any,
    clickable: list[ClickableTray],
):
    root = window.return_value
    root.reveal.side_effect = RuntimeError("boom")

    def drive(poll: Callable[[], None]) -> None:
        root.after.reset_mock()
        clickable[0].click("Show")
        clickable[0].click("Quit")

        with pytest.raises(RuntimeError, match="boom"):
            poll()

        root.after.assert_called_once_with(tray_bridge.POLL_MS, poll)
        poll()
        root.request_quit.assert_called_once_with()

    drive_window(root, drive)


def test_quitting_from_the_tray_cancels_the_poll_and_makes_no_tk_call_after_destroy(
    window: Any,
    clickable: list[ClickableTray],
):
    root = window.return_value

    def drive(poll: Callable[[], None]) -> None:
        root.request_quit.side_effect = root.on_quit
        root.after.return_value = "rescheduled"
        clickable[0].clicks_while_stopping = ["Show"]
        clickable[0].click("Quit")
        poll()
        root.after_cancel.assert_called_once_with("rescheduled")
        root.reveal.assert_not_called()
        assert root.mock_calls[-1] == call.destroy()

    drive_window(root, drive)


@pytest.mark.gui
def test_tray_clicks_while_the_tray_stops_do_not_block_a_real_window_from_quitting(
    lock: Path,
    clickable: list[ClickableTray],
    monkeypatch: pytest.MonkeyPatch,
):
    assert lock
    errors: list[object] = []
    states: list[str] = []
    mainloop = Application.mainloop

    def drive(root: Application) -> None:
        root.report_callback_exception = lambda *args: errors.append(args)
        root.withdraw()
        tray = clickable[0]
        tray.clicks_while_stopping = ["Show", "Quit"]
        tray.click("Show")

        def quit_from_tray() -> None:
            states.append(root.state())
            tray.click("Quit")

        root.after(tray_bridge.POLL_MS * 3, quit_from_tray)
        mainloop(root)

    monkeypatch.setattr(Application, "mainloop", drive)

    result = runner.invoke(app, ["gui"])

    if "could not open the window" in result.output:
        pytest.skip("no display server available")

    assert result.exit_code == 0, result.exception
    assert states == ["normal"]
    assert errors == []
    assert clickable[0].blocked == []


@pytest.mark.gui
def test_the_running_window_shows_itself_and_loads_the_requested_favourite(
    lock: Path, monkeypatch: pytest.MonkeyPatch
):
    seen: dict[str, object] = {}

    def drive(root: Application) -> None:
        root.withdraw()
        sent: list[bool] = []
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

        root.editor.write()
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

    with SingleInstance(lock) as guard:
        assert guard.acquired


def test_a_simulated_first_launch_opens_beside_a_running_studio(
    taken: list[Message], window: Any, mocker: MockerFixture
):
    tray = mocker.patch.object(gui_cli, "create_tray_icon")

    result = runner.invoke(app, ["gui", "--first-launch"])

    assert result.exit_code == 0, result.output
    assert taken == []
    # Nothing saved is read or replaced
    assert window.call_args.kwargs["layout_file"] is None
    window.return_value.greet.assert_called_once()
    tray.assert_not_called()


def test_the_launcher_moves_things_as_the_setting_says(
    window: Any, monkeypatch: pytest.MonkeyPatch
):
    assert window
    monkeypatch.setattr(gui_cli.config, "load", lambda: Settings(animations=False))
    runner.invoke(app, ["gui", "--no-tray"])
    assert not motion.enabled()

    monkeypatch.setattr(gui_cli.config, "load", Settings)
    runner.invoke(app, ["gui", "--no-tray"])
    assert motion.enabled()

    monkeypatch.setattr(gui_cli, "reduced", lambda: True)
    runner.invoke(app, ["gui", "--no-tray"])
    assert not motion.enabled()


def test_the_last_presence_is_shown_at_the_start_when_the_setting_asks(
    window: Any, monkeypatch: pytest.MonkeyPatch
):
    shown = window.return_value.resume_presence
    runner.invoke(app, ["gui", "--no-tray"])
    shown.assert_not_called()

    monkeypatch.setattr(gui_cli.config, "load", lambda: Settings(autoconnect=True))
    runner.invoke(app, ["gui", "--no-tray"])
    shown.assert_called_once()
