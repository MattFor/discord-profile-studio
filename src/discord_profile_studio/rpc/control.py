import contextlib
import getpass
import hashlib
import json
import os
import secrets
import sys
from collections.abc import Callable
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener
from pathlib import Path
from threading import Event, Thread
from types import TracebackType
from typing import Any, cast

from discord_profile_studio.core.exceptions import AlreadyRunningError
from discord_profile_studio.core.paths import FILE_MODE, ensure_private, runtime_dir, write_private

type Message = dict[str, Any]

# Seconds between accepts while the listener fails, so a broken one never spins
RETRY = 0.05
# Connections that wait while the runner answers one; macOS refuses any past it at once
BACKLOG = 16


def address() -> str:
    if sys.platform == "win32":
        digest = hashlib.sha256(str(runtime_dir().resolve()).casefold().encode()).hexdigest()[:16]
        return rf"\\.\pipe\discord-profile-studio-{getpass.getuser()}-{digest}"

    return str(runtime_dir() / "presence.sock")


def key_file() -> Path:
    return runtime_dir() / "presence.key"


def lock_file() -> Path:
    return runtime_dir() / "presence.lock"


def _lock(path: Path) -> int | None:
    fd = os.open(ensure_private(path), os.O_RDWR | os.O_CREAT, FILE_MODE)

    try:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None

    return fd


def _unlock(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt  # noqa: PLC0415

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    os.close(fd)


def running() -> bool:
    path = lock_file()

    if not path.exists():
        return False

    try:
        fd = os.open(path, os.O_RDWR)
    except FileNotFoundError:
        return False

    try:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return True

    _unlock(fd)
    return False


# None when no presence is running
def ask(message: Message) -> Message | None:
    try:
        with Client(address(), authkey=key_file().read_bytes()) as connection:
            connection.send_bytes(json.dumps(message).encode())
            return cast("Message", json.loads(connection.recv_bytes()))
    except (OSError, EOFError, ValueError, AuthenticationError):
        return None


def _serve(listener: Listener, handle: Callable[[Message], Message], stopped: Event) -> None:
    while not stopped.is_set():
        try:
            connection = listener.accept()
        except (AuthenticationError, EOFError, ConnectionError):
            continue
        except OSError:
            stopped.wait(RETRY)
            continue

        with connection:
            if stopped.is_set():
                return

            try:
                request = cast("Message", json.loads(connection.recv_bytes()))
                connection.send_bytes(json.dumps(handle(request)).encode())
            except (OSError, EOFError, ValueError):
                continue


class Server:
    def __init__(self, listener: Listener, fd: int, key_path: Path, key: bytes) -> None:
        self._listener = listener
        self._fd = fd
        self._key_path = key_path
        self._key = key
        self._stopped = Event()
        self._thread: Thread | None = None
        self._closed = False

    def start(self, handle: Callable[[Message], Message]) -> None:
        self._thread = Thread(
            target=_serve,
            args=(self._listener, handle, self._stopped),
            daemon=True,
            name="dps-control",
        )
        self._thread.start()

    def close(self) -> None:
        if self._closed:
            return

        self._closed = True
        self._stopped.set()
        endpoint = str(self._listener.address)

        if sys.platform != "win32" or self._thread is None:
            self._listener.close()

            if self._thread is not None:
                self._thread.join(2.0)
        else:
            # Let _serve exit before closing PipeListener so it cannot queue a fresh handle
            self._thread.join(0.02)

            if self._thread.is_alive():

                def wake() -> None:
                    with (
                        contextlib.suppress(OSError, EOFError, AuthenticationError),
                        Client(endpoint, authkey=self._key),
                    ):
                        pass

                waker = Thread(target=wake, daemon=True)
                waker.start()
                self._thread.join(2.0)
                self._listener.close()
                waker.join(1.0)
            else:
                self._listener.close()

        self._key_path.unlink(missing_ok=True)
        _unlock(self._fd)

    def __enter__(self) -> "Server":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


def listen(handle: Callable[[Message], Message]) -> Server:
    fd = _lock(lock_file())

    if fd is None:
        msg = "a presence runner is already running"
        raise AlreadyRunningError(msg)

    # Also detect an older runner started before presence.lock existed
    if ask({"cmd": "status"}) is not None:
        _unlock(fd)
        msg = "a presence runner is already running"
        raise AlreadyRunningError(msg)

    listener: Listener | None = None
    endpoint = address()

    try:
        key = secrets.token_bytes(32)
        key_path = key_file()

        # Holding the lock proves any socket on disk was left behind by a crash
        if sys.platform != "win32":
            ensure_private(Path(endpoint)).unlink(missing_ok=True)

        # Bind before writing the key so a failed bind never overwrites a live runner's key
        listener = Listener(endpoint, backlog=BACKLOG, authkey=key)
        write_private(key_path, key)
    except BaseException:
        if listener is not None:
            listener.close()

        _unlock(fd)
        raise

    server = Server(listener, fd, key_path, key)
    server.start(handle)
    return server
