import os
import select
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from io import FileIO, RawIOBase
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _typeshed import ReadableBuffer

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import ConfigError, DiscordUnavailableError

TIMEOUT = 5.0
# Seconds between checks for an answer on a Windows pipe
POLL = 0.01
# Where Linux keeps the runtime folder of each user
RUNTIME_ROOT = "/run/user"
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

    # A shell from SSH, cron or runit can lack the variable, Discord's folder is there all the same
    usual = f"{RUNTIME_ROOT}/{os.getuid()}"
    found = (os.environ.get("XDG_RUNTIME_DIR"), usual, tempfile.gettempdir())
    roots = dict.fromkeys(filter(None, found))
    return [
        f"{root}/{sub}discord-ipc-{n}"
        for root in roots
        for sub in SUBDIRECTORIES
        for n in range(10)
    ]


# A blocking pipe read cannot time out, so a read starts only once Discord has written
class TimedPipe(FileIO):
    def __init__(
        self,
        file: str | int,
        waiting: Callable[[int], int],
        cancel: Callable[[int], object] = lambda _: None,
    ) -> None:
        super().__init__(file, "r+b")
        self._waiting: Callable[[int], int] = waiting
        # Ends a write that hangs, which then fails
        self._cancel: Callable[[int], object] = cancel

    def answered(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds

        while not self._waiting(self.fileno()):
            if time.monotonic() >= deadline:
                return False

            time.sleep(POLL)

        return True

    def read(self, size: int | None = -1, /) -> bytes | None:
        if not self.answered(TIMEOUT):
            msg = "Discord did not answer in time"
            raise TimeoutError(msg)

        return super().read(size)

    # A hung Discord stops reading, and a full pipe would then hold the write for good
    def write(self, data: "ReadableBuffer", /) -> int:
        timer = threading.Timer(TIMEOUT, self._cancel, (self.fileno(),))
        timer.start()

        try:
            return super().write(data)
        finally:
            timer.cancel()


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    _peek.argtypes = (
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
    )
    _peek.restype = wintypes.BOOL

    # Bytes Discord wrote that are not read yet; fails once Discord closed the pipe
    def _waiting(fd: int) -> int:
        available = wintypes.DWORD()

        if not _peek(msvcrt.get_osfhandle(fd), None, 0, None, ctypes.byref(available), None):
            raise ctypes.WinError(ctypes.get_last_error())

        return available.value

    _cancel_io = ctypes.WinDLL("kernel32", use_last_error=True).CancelIoEx
    _cancel_io.argtypes = (wintypes.HANDLE, wintypes.LPVOID)
    _cancel_io.restype = wintypes.BOOL

    def _cancel(fd: int) -> object:
        return _cancel_io(msvcrt.get_osfhandle(fd), None)


def _open(path: str) -> RawIOBase:
    if sys.platform == "win32":
        return TimedPipe(path, _waiting, _cancel)

    # The temp folder is shared: another user could wait there, or leave a link
    if os.lstat(path).st_uid != os.getuid():
        msg = f"{path} belongs to another user"
        raise PermissionError(msg)

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.connect(path)
        # The file keeps the socket open after the with block closes this handle
        return sock.makefile("rwb", buffering=0)


# If Discord wrote something or hung up within this time. A read that timed out would end the socket
def answered(pipe: RawIOBase, seconds: float) -> bool:
    if isinstance(pipe, TimedPipe):
        return pipe.answered(seconds)

    return bool(select.select([pipe], [], [], seconds)[0])


def discover() -> RawIOBase:
    try:
        wanted = config.load().discord_client
    except ConfigError:
        wanted = 0

    for path in candidate_sockets():
        if wanted and not path.endswith(f"-ipc-{wanted - 1}"):
            continue

        try:
            return _open(path)
        except OSError:
            continue

    msg = (
        f"Discord client {wanted} is not running, and the settings name no other"
        if wanted
        else "Discord is not running, or its IPC socket could not be found"
    )
    raise DiscordUnavailableError(msg)


# The numbers of the Discord clients that run, as the setting counts them
def clients() -> list[int]:
    found: set[int] = set()

    for path in candidate_sockets():
        with suppress(OSError):
            _open(path).close()
            found.add(int(path.rpartition("-")[2]) + 1)

    return sorted(found)


def is_discord_running() -> bool:
    try:
        discover().close()
    except DiscordUnavailableError:
        return False

    return True
