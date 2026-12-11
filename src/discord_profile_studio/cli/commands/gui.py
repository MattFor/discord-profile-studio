import ctypes
import queue
import sys
import time
import tkinter as tk
from collections.abc import Callable
from functools import partial

import typer

from discord_profile_studio.cli.console import fail, success
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import favourites_file, lock_file, window_file
from discord_profile_studio.gui.app import Application
from discord_profile_studio.gui.controller import StudioController
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import notifications
from discord_profile_studio.system.single_instance import SingleInstance
from discord_profile_studio.tray.icon import TrayIcon
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

app = typer.Typer(
    no_args_is_help=False,
    invoke_without_command=True,
    help="Open the studio window, or bring a running one to the front.",
)

# How often the window picks up requests from a second launch
POLL_MS = 200
HANDOFF_SECONDS = 5.0
RETRY_SECONDS = 0.1
ASFW_ANY = -1

log = get(__name__)


# Menu actions run on the tray's thread, so they only queue work for the Tk thread
def create_tray_icon(
    actions: queue.Queue[Callable[[], None]],
    *,
    favourite: str | None,
    on_show: Callable[[], None],
    on_quit: Callable[[], None],
) -> TrayIcon:
    menu = TrayMenu(
        items=[
            TrayMenuItem(
                label="Show",
                action=partial(actions.put, on_show),
                default=True,
            ),
            TrayMenuItem(
                label="Quit",
                action=partial(actions.put, on_quit),
            ),
        ],
    )

    title = "Discord Profile Studio"
    if favourite:
        title += f" — {favourite}"

    icon = TrayIcon(menu)
    icon.set_tooltip(title)
    return icon


def _acquire(guard: SingleInstance) -> bool:
    try:
        return guard.acquire()
    except OSError as e:
        # An unusable runtime dir should not keep the window from opening
        log.warning("running without the single-instance guard: %s", e)
        return True


# True once the running window took the request, False when this launch holds the lock
def _hand_off(guard: SingleInstance, favourite: str | None) -> bool:
    deadline = time.monotonic() + HANDOFF_SECONDS

    if sys.platform == "win32":
        # Windows only lets the running window take focus if this launch, started from the
        # foreground, allows it
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)

    # Retried, the running one may still be starting up or just quitting
    while not _acquire(guard):
        if guard.notify_existing({"favourite": favourite}):
            return True

        if time.monotonic() > deadline:
            fail("Discord Profile Studio is already running but did not answer")

        time.sleep(RETRY_SECONDS)

    return False


def _window(state: AppState) -> Application:
    repository = FavouriteRepository(favourites_file())
    controller = StudioController(state, repository, BackgroundPresence())

    try:
        root = Application(
            state, controller, layout_file=window_file(), notify=notifications.notify
        )
    except tk.TclError as e:
        fail(f"could not open the window, is a display available? ({e})")

    root.build()
    return root


def _start_tray(
    root: Application,
    actions: queue.Queue[Callable[[], None]],
    favourite: str | None,
) -> TrayIcon | None:
    try:
        icon = create_tray_icon(
            actions,
            favourite=favourite,
            on_show=root.reveal,
            on_quit=root.request_quit,
        )
        icon.start()
    except Exception as e:
        # Unsupported platforms or missing tray support still open the window
        log.warning("running without a tray icon: %s", e)
        return None

    return icon


def _launch(
    *,
    favourite: str | None,
    minimized: bool,
    tray: bool,
) -> None:
    state = AppState()

    if favourite:
        try:
            state.set_current(FavouriteRepository(favourites_file()).get(favourite))
        except StudioError as e:
            fail(str(e))

    guard = SingleInstance(lock_file())

    if _hand_off(guard, favourite):
        success("Discord Profile Studio is already running, brought its window to the front")
        return

    try:
        _run(guard, state, favourite=favourite, minimized=minimized, tray=tray)
    finally:
        guard.release()


def _run(
    guard: SingleInstance,
    state: AppState,
    *,
    favourite: str | None,
    minimized: bool,
    tray: bool,
) -> None:
    root = _window(state)
    actions: queue.Queue[Callable[[], None]] = queue.Queue()
    tray_icon = _start_tray(root, actions, favourite) if tray else None
    closed = False

    def quit_app() -> None:
        nonlocal closed

        if tray_icon is not None:
            tray_icon.stop()

        closed = True
        root.after_cancel(poll_job)
        root.destroy()

    # Closing hides to the tray; without a live one it quits, after the unsaved-changes question
    def on_close() -> None:
        if tray_icon is not None and tray_icon.running:
            root.hide()
        else:
            root.request_quit()

    # Only the Tk thread touches Tk, and a request sent before mainloop starts waits its turn
    def poll() -> None:
        nonlocal tray_icon, poll_job
        # Rescheduled first so one bad request or action cannot stop polling
        poll_job = root.after(POLL_MS, poll)

        if tray_icon is not None and not tray_icon.running:
            tray_icon = None

            if root.state() == "withdrawn":
                root.reveal()

        for request in guard.take_all():
            root.handle_request(request.get("favourite"))

        while not closed:
            try:
                action = actions.get_nowait()
            except queue.Empty:
                return

            action()

    root.on_quit = quit_app
    root.protocol("WM_DELETE_WINDOW", on_close)

    if minimized:
        # Without a tray icon a hidden window could only come back through a second launch
        if tray_icon is not None and tray_icon.running:
            root.withdraw()
        else:
            root.iconify()

    poll_job = root.after(POLL_MS, poll)
    root.mainloop()


@app.callback(invoke_without_command=True)
def launch(
    favourite: str | None = typer.Option(
        None,
        "--favourite",
        "-f",
        metavar="NAME",
        help="Favourite to load when the window opens.",
    ),
    minimized: bool = typer.Option(
        False,
        "--minimized",
        help="Start hidden in the tray, or minimised when there is no tray.",
    ),
    tray: bool = typer.Option(
        True,
        "--tray/--no-tray",
        help="Keep an icon in the system tray and close the window to it.",
    ),
) -> None:
    _launch(
        favourite=favourite,
        minimized=minimized,
        tray=tray,
    )
