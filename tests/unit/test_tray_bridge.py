from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.gui.tray_bridge import POLL_MS, TrayBridge
from discord_profile_studio.system.single_instance import Message
from discord_profile_studio.tray.icon import TrayIcon


@pytest.fixture
def root(mocker: MockerFixture) -> Any:
    window = mocker.Mock()
    window.state.return_value = "normal"
    window.after.return_value = "job"
    window.presence_running = False
    window.presence_busy = False
    return window


@pytest.fixture
def tray(mocker: MockerFixture) -> Any:
    icon = mocker.Mock(spec=TrayIcon)
    icon.running = True
    return icon


def bridge_for(root: Any, tray: Any = None, requests: list[Message] | None = None) -> TrayBridge:
    bridge = TrayBridge(root, lambda: requests or [])
    bridge.tray = tray
    return bridge


def test_install_wires_quit_close_and_schedules_polling(root: Any):
    bridge = bridge_for(root)

    bridge.install()

    assert root.on_quit == bridge.quit
    root.protocol.assert_called_once_with("WM_DELETE_WINDOW", bridge.on_close)
    root.after.assert_called_once_with(POLL_MS, bridge.poll)


def test_minimized_with_a_live_tray_withdraws(root: Any, tray: Any):
    bridge_for(root, tray).install(minimized=True)

    root.withdraw.assert_called_once_with()
    root.iconify.assert_not_called()


def test_minimized_without_a_tray_iconifies(root: Any):
    bridge_for(root).install(minimized=True)

    root.iconify.assert_called_once_with()
    root.withdraw.assert_not_called()


def test_closing_with_a_live_tray_hides_the_window(root: Any, tray: Any):
    bridge_for(root, tray).on_close()

    root.hide.assert_called_once_with()
    root.request_quit.assert_not_called()


def test_closing_with_close_to_tray_off_asks_to_quit_despite_a_live_tray(root: Any, tray: Any):
    bridge = TrayBridge(root, list, close_to_tray=lambda: False)
    bridge.tray = tray

    bridge.on_close()

    root.request_quit.assert_called_once_with()
    root.hide.assert_not_called()


def test_close_to_tray_is_read_on_every_close(root: Any, tray: Any):
    answers = iter([True, False])
    bridge = TrayBridge(root, list, close_to_tray=lambda: next(answers))
    bridge.tray = tray

    bridge.on_close()
    bridge.on_close()

    root.hide.assert_called_once_with()
    root.request_quit.assert_called_once_with()


def test_closing_with_a_dead_tray_asks_to_quit(root: Any, tray: Any):
    tray.running = False

    bridge_for(root, tray).on_close()

    root.request_quit.assert_called_once_with()


@pytest.mark.parametrize("connected", [True, False])
def test_poll_gives_the_tray_the_state_of_the_connection(root: Any, tray: Any, *, connected: bool):
    root.presence_connected = connected

    bridge_for(root, tray).poll()

    tray.set_state.assert_called_once_with(connected=connected)


def test_toggle_starts_the_presence_when_none_is_running(root: Any):
    bridge_for(root).toggle_presence()

    root.show_presence.assert_called_once_with()
    root.stop_presence.assert_not_called()


def test_toggle_stops_a_running_presence(root: Any):
    root.presence_running = True

    bridge_for(root).toggle_presence()

    root.stop_presence.assert_called_once_with()
    root.show_presence.assert_not_called()


def test_a_toggle_while_the_presence_is_busy_runs_once_it_is_done(root: Any):
    bridge = bridge_for(root)
    root.presence_busy = True
    bridge.enqueue(bridge.toggle_presence)

    bridge.poll()
    bridge.poll()

    root.show_presence.assert_not_called()
    root.stop_presence.assert_not_called()

    root.presence_busy = False
    root.presence_running = True
    bridge.poll()
    bridge.poll()

    root.stop_presence.assert_called_once_with()
    root.show_presence.assert_not_called()


def test_poll_runs_queued_actions_on_its_own_thread_in_order(root: Any):
    bridge = bridge_for(root)
    ran: list[int] = []
    bridge.enqueue(lambda: ran.append(1))
    bridge.enqueue(lambda: ran.append(2))

    bridge.poll()

    assert ran == [1, 2]
    root.after.assert_called_once_with(POLL_MS, bridge.poll)


def test_a_right_click_opens_the_menu_at_the_next_poll(root: Any, mocker: MockerFixture):
    made = mocker.patch("tkinter.Menu").return_value
    bridge = bridge_for(root)

    bridge.popup(300, 20)
    made.tk_popup.assert_not_called()
    bridge.poll()

    labels = [call.kwargs["label"] for call in made.add_command.call_args_list]
    assert labels == ["Show", "Start/stop presence", "Quit"]
    made.tk_popup.assert_called_once_with(300, 20)

    made.add_command.call_args_list[0].kwargs["command"]()
    bridge.poll()
    root.reveal.assert_called_once_with()


def test_poll_hands_second_launch_requests_to_the_window(root: Any):
    bridge_for(root, requests=[{"favourite": "Coding"}, {}]).poll()

    assert [c.args for c in root.handle_request.call_args_list] == [("Coding",), (None,)]


def test_a_tray_that_died_reveals_a_withdrawn_window_once(root: Any, tray: Any):
    tray.running = False
    root.state.return_value = "withdrawn"
    bridge = bridge_for(root, tray)

    bridge.poll()
    bridge.poll()

    assert bridge.tray is None
    root.reveal.assert_called_once_with()


def test_quit_stops_the_tray_cancels_polling_and_destroys(root: Any, tray: Any):
    bridge = bridge_for(root, tray)
    bridge.install()

    bridge.quit()

    tray.stop.assert_called_once_with()
    root.after_cancel.assert_called_once_with("job")
    root.destroy.assert_called_once_with()


def test_actions_queued_after_quit_are_dropped(root: Any):
    bridge = bridge_for(root)
    ran: list[str] = []
    bridge.enqueue(bridge.quit)
    bridge.enqueue(lambda: ran.append("late"))

    bridge.poll()

    assert ran == []
    root.destroy.assert_called_once_with()
