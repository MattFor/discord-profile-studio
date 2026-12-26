from collections.abc import Callable
from functools import partial

from discord_profile_studio.core.language import tr
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

type Action = Callable[[], None]
type Enqueue = Callable[[Action], None]

SHOW = tr("Show")
TOGGLE_PRESENCE = tr("Start/stop presence")
QUIT = tr("Quit")


# Menu actions run on the tray's thread, so each one only hands its work to enqueue
def build_menu(
    enqueue: Enqueue,
    *,
    show: Action,
    toggle_presence: Action,
    quit_app: Action,
) -> TrayMenu:
    return TrayMenu(
        items=[
            TrayMenuItem(label=SHOW, action=partial(enqueue, show), default=True),
            TrayMenuItem(label=TOGGLE_PRESENCE, action=partial(enqueue, toggle_presence)),
            TrayMenuItem(separator=True),
            TrayMenuItem(label=QUIT, action=partial(enqueue, quit_app)),
        ],
    )
