import os
import socket
import sys
import tempfile
from io import RawIOBase

from discord_profile_studio.core.exceptions import DiscordUnavailableError

TIMEOUT = 5.0
# Discord, then the snap and flatpak sandboxes of Discord and Vesktop
SUBDIRECTORIES = (
    "",
    "app/com.discordapp.Discord/",
    "snap.discord/",
    "app/dev.vencord.Vesktop/",
    ".flatpak/dev.vencord.Vesktop/xdg-run/",
)


def candidate_sockets() -> list[str]:
    if sys.platform == "win32":
        return [rf"\\?\pipe\discord-ipc-{n}" for n in range(10)]

    roots = dict.fromkeys(filter(None, (os.environ.get("XDG_RUNTIME_DIR"), tempfile.gettempdir())))
    return [
        f"{root}/{sub}discord-ipc-{n}"
        for root in roots
        for sub in SUBDIRECTORIES
        for n in range(10)
    ]


def _open(path: str) -> RawIOBase:
    if sys.platform == "win32":
        # ponytail: pipe reads have no timeout, a hung Discord blocks the caller
        return open(path, "r+b", buffering=0)  # noqa: PTH123

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.connect(path)
        # The file keeps the socket open after the with block closes this handle
        return sock.makefile("rwb", buffering=0)


def discover() -> RawIOBase:
    for path in candidate_sockets():
        try:
            return _open(path)
        except OSError:
            continue

    msg = "Discord is not running, or its IPC socket could not be found"
    raise DiscordUnavailableError(msg)


def is_discord_running() -> bool:
    try:
        discover().close()
    except DiscordUnavailableError:
        return False

    return True
