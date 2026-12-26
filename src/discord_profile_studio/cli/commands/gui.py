import ctypes
import os
import sys
import time
import tkinter as tk

import typer

from discord_profile_studio.cli.console import fail, success
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import ConfigError, StudioError
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import (
    draft_file,
    favourites_file,
    lock_file,
    window_file,
)
from discord_profile_studio.gui import language, layout, motion
from discord_profile_studio.gui.app import Application
from discord_profile_studio.gui.controller import StudioController
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tray_bridge import TrayBridge
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.storage import languages
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import notifications
from discord_profile_studio.system.launcher import APP_ID, start, window_command
from discord_profile_studio.system.reduced_motion import reduced
from discord_profile_studio.system.single_instance import SingleInstance
from discord_profile_studio.tray.icon import TrayIcon
from discord_profile_studio.tray.menu import TrayMenu

app = typer.Typer(
    no_args_is_help=False,
    invoke_without_command=True,
    help="Open the studio window, or bring a running one to the front.",
)

HANDOFF_SECONDS = 5.0
RETRY_SECONDS = 0.1
# The first window waits for its language, but not long
LANGUAGE_SECONDS = 5.0
ASFW_ANY = -1

log = get(__name__)

# Imported before the window: its constants already hold the texts of the language
_ = language


def create_tray_icon(menu: TrayMenu, *, favourite: str | None) -> TrayIcon:
    title = "Discord Profile Studio"
    if favourite:
        title += f" — {favourite}"

    icon = TrayIcon(menu)
    icon.set_tooltip(title)
    return icon


def _settings() -> config.Settings:
    try:
        return config.load()
    except ConfigError as e:
        log.warning("using the default settings, the file could not be read: %s", e)
        return config.defaults()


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


# On a new computer, gets the language of the system. True when the studio has to start again to
# show it, the window reads its texts on import
def _follow_system(*, first_launch: bool) -> bool:
    code = languages.of_system()
    known = os.environ.get(languages.VARIABLE) or (
        not first_launch and (language.chosen() or layout.load(window_file()).guided)
    )

    if known or code is None or code == languages.ENGLISH or code not in languages.offered():
        return False

    try:
        languages.install(code, LANGUAGE_SECONDS)

        if first_launch:
            # The simulated one saves nothing
            os.environ[languages.VARIABLE] = code
        else:
            settings = config.load()
            settings.language = code
            config.save(settings)
    except StudioError as e:
        log.warning("starting in English: %s", e)
        return False

    return True


def _window(state: AppState, *, first_launch: bool) -> Application:
    repository = FavouriteRepository(favourites_file())
    controller = StudioController(state, repository, BackgroundPresence())
    motion.enable(on=_settings().animations and not reduced())

    try:
        root = Application(
            state,
            controller,
            layout_file=None if first_launch else window_file(),
            draft_file=None if first_launch else draft_file(),
            notify=notifications.notify,
        )
    except tk.TclError as e:
        fail(f"could not open the window, is a display available? ({e})")

    root.build()
    return root


def _start_tray(bridge: TrayBridge, favourite: str | None) -> TrayIcon | None:
    try:
        icon = create_tray_icon(bridge.menu(), favourite=favourite)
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
    first_launch: bool = False,
) -> None:
    state = AppState()

    if favourite:
        try:
            state.set_current(FavouriteRepository(favourites_file()).get(favourite))
        except StudioError as e:
            fail(str(e))

    guard = SingleInstance(lock_file())

    # The simulated one opens beside a studio that runs
    if not first_launch and _hand_off(guard, favourite):
        success("Discord Profile Studio is already running, brought its window to the front")
        return

    if _follow_system(first_launch=first_launch):
        guard.release()
        options = {
            f"--favourite={favourite}": favourite,
            "--minimized": minimized,
            "--no-tray": not tray,
            "--first-launch": first_launch,
        }
        start([*window_command(), *(option for option, on in options.items() if on)])
        return

    again = False

    try:
        again = _run(
            guard,
            state,
            favourite=favourite,
            minimized=minimized,
            tray=tray and not first_launch,
            first_launch=first_launch,
        )
    finally:
        guard.release()

    # Only now, or the new one would find this one and bring it to the front
    if again:
        start(window_command())


def _run(
    guard: SingleInstance,
    state: AppState,
    *,
    favourite: str | None,
    minimized: bool,
    tray: bool,
    first_launch: bool,
) -> bool:
    if sys.platform == "win32":
        # The taskbar and the notifications then show the studio, not Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)

    root = _window(state, first_launch=first_launch)
    bridge = TrayBridge(root, guard.take_all, close_to_tray=lambda: _settings().close_to_tray)

    if tray:
        bridge.tray = _start_tray(bridge, favourite)

        if bridge.tray is not None:
            bridge.tray.on_popup(bridge.popup)

        # Windows shows one only through a tray icon
        if bridge.tray is not None and not notifications.supported():
            root.notify = bridge.tray.notify

    settings = _settings()
    hidden = not first_launch and settings.start_minimized
    bridge.install(minimized=minimized or hidden)
    root.greet()
    root.refresh_language()

    if not first_launch:
        root.resume_automatic()

    if settings.autoconnect and not first_launch:
        root.resume_presence()

    root.mainloop()
    return root.again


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
    first_launch: bool = typer.Option(
        False,
        "--first-launch",
        hidden=True,
        help="Open a second window as on a new computer, and forget its size and layout.",
    ),
) -> None:
    _launch(
        favourite=favourite,
        minimized=minimized,
        tray=tray,
        first_launch=first_launch,
    )
