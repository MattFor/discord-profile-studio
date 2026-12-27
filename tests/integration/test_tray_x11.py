import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any, ClassVar

import pytest

from discord_profile_studio.assets import TRAY_CONNECTED, TRAY_IDLE
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

if sys.platform != "linux":
    pytest.skip("X11 trays are on Linux", allow_module_level=True)

from Xlib import X, display, error, protocol

pytestmark = [pytest.mark.linux, pytest.mark.gui]

SIZE = 24
WAIT = 5.0
THREAD = "x11-tray-test"


def until[T](ready: Callable[[], T | None]) -> T:
    deadline = time.monotonic() + WAIT

    while time.monotonic() < deadline:
        if found := ready():
            return found

        time.sleep(0.02)

    pytest.fail("nothing happened in time")


# What a panel does: own the tray, take the window of an icon and give it a size
class Panel:
    def __init__(self, *, alpha: bool) -> None:
        self.display: Any = display.Display()
        screen = self.display.screen()
        self.window: Any = screen.root.create_window(0, 0, SIZE, SIZE, 0, screen.root_depth)
        atom = self.display.intern_atom
        depths = [depth for depth in screen.allowed_depths if depth.depth == 32]

        if alpha:
            visual = depths[0].visuals[0].visual_id
            name = atom("_NET_SYSTEM_TRAY_VISUAL")
            self.window.change_property(name, atom("VISUALID"), 32, [visual])

        self.window.set_selection_owner(atom("_NET_SYSTEM_TRAY_S0"), X.CurrentTime)
        self.window.map()
        started = protocol.event.ClientMessage(
            window=screen.root,
            client_type=atom("MANAGER"),
            data=(32, [X.CurrentTime, atom("_NET_SYSTEM_TRAY_S0"), self.window.id, 0, 0]),
        )
        screen.root.send_event(started, event_mask=X.StructureNotifyMask)
        self.display.sync()

    def docked(self) -> Any:
        while self.display.pending_events():
            event = self.display.next_event()

            if event.type == X.ClientMessage:
                icon = self.display.create_resource_object("window", event.data[1][2])
                icon.reparent(self.window, 0, 0)
                icon.configure(width=SIZE, height=SIZE)
                icon.map()
                self.display.sync()
                return icon

        return None

    # Blue, green, red and alpha of each pixel
    def picture(self, icon: Any) -> bytes | None:
        try:
            data = icon.get_image(0, 0, SIZE, SIZE, X.ZPixmap, 0xFFFFFFFF).data
        except error.BadMatch:
            return None

        return data if any(data) else None

    # With a mask, only a program that asked for the clicks gets them, as with a real mouse
    def click(self, icon: Any, button: int) -> None:
        for kind, mask in (
            (protocol.event.ButtonPress, X.ButtonPressMask),
            (protocol.event.ButtonRelease, X.ButtonReleaseMask),
        ):
            event = kind(
                time=X.CurrentTime,
                root=self.display.screen().root,
                window=icon,
                child=X.NONE,
                root_x=300,
                root_y=20,
                event_x=5,
                event_y=5,
                state=0,
                detail=button,
                same_screen=1,
            )
            icon.send_event(event, event_mask=mask)

        self.display.sync()


@pytest.fixture
def clicks() -> list[object]:
    return []


@pytest.fixture
def tray(clicks: list[object], monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    monkeypatch.setenv("PYSTRAY_BACKEND", "xorg")

    for name in [name for name in sys.modules if name.startswith("pystray")]:
        monkeypatch.delitem(sys.modules, name)

    for name in ("_x11", "_pystray", "linux"):
        monkeypatch.delitem(
            sys.modules, f"discord_profile_studio.tray.backends.{name}", raising=False
        )

    from discord_profile_studio.tray.backends.linux import LinuxTray  # noqa: PLC0415

    backend = LinuxTray()
    backend.popup = lambda x, y: clicks.append((x, y))
    yield backend
    backend.stop()

    # An icon that is still there would dock in the panel of the next test
    for thread in threading.enumerate():
        if thread.name == THREAD:
            thread.join(WAIT)
            assert not thread.is_alive()


def start(tray: Any, clicks: list[object], name: str = "Studio") -> None:
    menu = TrayMenu([TrayMenuItem("Show", lambda: clicks.append("show"), default=True)])
    threading.Thread(
        target=tray.run, args=(menu, TRAY_CONNECTED, name), name=THREAD, daemon=True
    ).start()


def test_the_icon_is_transparent_around_its_shape(tray: Any, clicks: list[object]):
    panel = Panel(alpha=True)
    start(tray, clicks)
    icon = until(panel.docked)
    picture = until(lambda: panel.picture(icon))
    middle = (SIZE * SIZE // 2 + SIZE // 2) * 4

    assert icon.get_geometry().depth == 32
    assert picture[:4] == bytes(4)
    assert picture[middle + 3] == 255
    # A colour above the alpha is not possible in what X11 expects, and shows as a stray dot
    assert all(max(picture[i : i + 3]) <= picture[i + 3] for i in range(0, len(picture), 4))


def test_a_tray_without_transparency_still_shows_the_icon(tray: Any, clicks: list[object]):
    panel = Panel(alpha=False)
    start(tray, clicks)
    icon = until(panel.docked)

    assert icon.get_geometry().depth == panel.display.screen().root_depth
    # What was on the screen before can show for a moment
    assert until(lambda: (panel.picture(icon) or b"-")[:3] == bytes(3))


def test_a_tray_that_starts_later_gets_the_icon(
    tray: Any, clicks: list[object], caplog: pytest.LogCaptureFixture
):
    start(tray, clicks)
    until(lambda: (tray._icon is not None and tray._icon.visible) or None)
    assert "Failed to dock" not in caplog.text
    panel = Panel(alpha=True)
    icon = until(panel.docked)

    assert icon.get_geometry().depth == 32
    assert until(lambda: panel.picture(icon))


@pytest.mark.parametrize("alpha", [True, False])
def test_the_icon_asks_the_panel_for_room(tray: Any, clicks: list[object], *, alpha: bool):
    panel = Panel(alpha=alpha)
    start(tray, clicks)

    hints = until(panel.docked).get_wm_normal_hints()

    assert hints is not None
    assert (hints.min_width, hints.min_height) == (24, 24)


def test_a_new_state_changes_the_picture(tray: Any, clicks: list[object]):
    panel = Panel(alpha=True)
    start(tray, clicks)
    icon = until(panel.docked)
    before = until(lambda: panel.picture(icon))

    tray.update(TrayMenu([]), TRAY_IDLE, "Studio")

    assert until(lambda: panel.picture(icon) not in {before, None})


# Xlib writes names in Latin-1 and fails on any other letter
def test_a_name_in_any_script_reaches_the_panel(tray: Any, clicks: list[object]):
    panel = Panel(alpha=True)
    start(tray, clicks, "Studio — Łódź 夜")
    icon = until(panel.docked)

    def name() -> str:
        found = icon.get_full_text_property(panel.display.intern_atom("_NET_WM_NAME"))
        return found or ""

    assert until(name) == "Studio — Łódź 夜"

    tray.update(TrayMenu([]), TRAY_IDLE, "Zażółć")
    until(lambda: name() == "Zażółć" or None)


def test_the_left_button_opens_the_window_and_the_right_one_the_menu(
    tray: Any, clicks: list[object]
):
    panel = Panel(alpha=True)
    start(tray, clicks)
    icon = until(panel.docked)
    until(lambda: panel.picture(icon))

    panel.click(icon, 1)
    assert until(lambda: clicks) == ["show"]

    panel.click(icon, 3)
    until(lambda: len(clicks) == 2)
    assert clicks[1] == (300, 20)


# Another thread that is still sending makes Xlib return without a word
def test_a_flush_goes_on_until_the_request_is_sent():
    from discord_profile_studio.tray.backends._x11 import flush  # noqa: PLC0415

    class Connection:
        request_queue: ClassVar[list[str]] = ["close the window"]
        busy: int = 3

        def flush(self) -> None:
            self.busy -= 1

            if self.busy == 0:
                self.request_queue.clear()

    connection = Connection()
    flush(connection)
    assert connection.request_queue == []
