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
from queue import Queue
from threading import Event, Lock, Thread
from types import TracebackType
from typing import Any, cast

from discord_profile_studio.core.exceptions import AlreadyRunningError
from discord_profile_studio.core.paths import FILE_MODE, ensure_private, write_private

type Message = dict[str, Any]

# Seconds a second instance waits for the first before giving up
TIMEOUT = 2.0
# Seconds the first waits for its window to take a request, well inside TIMEOUT so a request
# is either taken and answered or dropped before the sender retries
ACK_TIMEOUT = TIMEOUT / 2
ACK = b"taken"
# Seconds between accepts while the listener fails, so a broken one never spins
RETRY = 0.05


# A message from a second launch, answered once the window's thread takes it
class Request:
    def __init__(self, message: Message) -> None:
        self.message: Message = message
        self._lock = Lock()
        self._done = Event()
        self._taken = False
        self._dropped = False

    # None when the sender already gave up and is retrying, so the retry is the one that counts
    def take(self) -> Message | None:
        with self._lock:
            if self._dropped:
                return None

            self._taken = True

        self._done.set()
        return self.message

    def wait(self, timeout: float) -> bool:
        self._done.wait(timeout)

        with self._lock:
            self._dropped = not self._taken
            return self._taken


# ponytail: one serve thread with no handshake timeout, a same-user client that connects and
# stays silent stalls hand-offs until it hangs up; serve each connection on its own thread if hit
def _serve(listener: Listener, handle: Callable[[Request], None], stopped: Event) -> None:
    while not stopped.is_set():
        try:
            connection = listener.accept()
        except (AuthenticationError, EOFError, ConnectionError):
            continue  # A peer with the wrong key or one that hung up mid-handshake
        except OSError:
            stopped.wait(RETRY)
            continue

        with connection:
            if stopped.is_set():
                return

            try:
                message: object = json.loads(connection.recv_bytes())

                if not isinstance(message, dict):
                    continue

                request = Request(cast("Message", message))
                handle(request)

                # Answered only once the window took it: a window that is quitting or stuck
                # stays silent, and the second launch retries until it can open its own
                if request.wait(ACK_TIMEOUT):
                    connection.send_bytes(ACK)
            except (OSError, EOFError, ValueError):
                continue


class SingleInstance:
    _fd: int
    _listener: Listener
    _key: bytes
    _stopped: Event
    _thread: Thread

    def __init__(self, lock_path: Path) -> None:
        self.lock_path: Path = lock_path
        self.acquired: bool = False
        self.key_path: Path = lock_path.with_suffix(".key")
        if sys.platform == "win32":
            digest = hashlib.sha256(str(lock_path.resolve()).casefold().encode()).hexdigest()[:16]
            self.address: str = rf"\\.\pipe\discord-profile-studio-gui-{getpass.getuser()}-{digest}"
        else:
            self.address = str(lock_path.with_suffix(".sock"))
        # Filled by the listener thread, drained by whoever owns the main loop
        self.requests: Queue[Request] = Queue()

    # The OS drops the lock when the process dies, so a crash never leaves it stale
    def acquire(self) -> bool:
        fd = os.open(ensure_private(self.lock_path), os.O_RDWR | os.O_CREAT, FILE_MODE)

        if not self._lock(fd):
            return False

        listener: Listener | None = None

        try:
            key = secrets.token_bytes(32)

            # Holding the lock proves a socket already there was left behind by a crash
            if sys.platform != "win32":
                Path(self.address).unlink(missing_ok=True)

            listener = Listener(self.address, authkey=key)
            write_private(self.key_path, key)
        except BaseException:
            if listener is not None:
                listener.close()

            # Nobody could reach this instance, so it must not keep others out either
            self._unlock(fd)
            raise

        self._fd = fd
        self._listener = listener
        self._key = key
        self._stopped = Event()
        self._thread = Thread(
            target=_serve,
            args=(listener, self.requests.put, self._stopped),
            daemon=True,
            name="dps-single-instance",
        )
        self._thread.start()
        self.acquired = True
        return True

    # Tests the lock alone: with no listener, no launch can hand this process a request
    def held(self) -> bool:
        try:
            fd = os.open(self.lock_path, os.O_RDWR)
        except FileNotFoundError:
            return False

        if not self._lock(fd):
            return True

        self._unlock(fd)
        return False

    def release(self) -> None:
        if not self.acquired:
            return

        # Closed first, so no request is taken that nobody will handle
        self._stopped.set()

        if sys.platform != "win32":
            self._listener.close()
            self._thread.join(2.0)
        else:
            # Let _serve exit before closing PipeListener so it cannot queue a fresh handle
            self._thread.join(0.02)

            if self._thread.is_alive():

                def wake() -> None:
                    with (
                        contextlib.suppress(OSError, EOFError, AuthenticationError),
                        Client(self.address, authkey=self._key),
                    ):
                        pass

                waker = Thread(target=wake, daemon=True)
                waker.start()
                self._thread.join(2.0)
                self._listener.close()
                waker.join(1.0)
            else:
                self._listener.close()

        self.key_path.unlink(missing_ok=True)
        self._unlock(self._fd)
        self.acquired = False

    # Messages the window has not taken yet, each taken once
    def take_all(self) -> list[Message]:
        taken: list[Message] = []

        while not self.requests.empty():
            message = self.requests.get_nowait().take()

            if message is not None:
                taken.append(message)

        return taken

    # False when the running instance did not take the message in time, callers retry
    def notify_existing(self, message: Message) -> bool:
        delivered = Event()

        def send() -> None:
            try:
                with Client(self.address, authkey=self.key_path.read_bytes()) as connection:
                    connection.send_bytes(json.dumps(message).encode())

                    if connection.poll(TIMEOUT) and connection.recv_bytes() == ACK:
                        delivered.set()
            except (OSError, EOFError, AuthenticationError):
                return

        # Client has no timeout, a holder that never answers would block forever
        sender = Thread(target=send, daemon=True, name="dps-notify")
        sender.start()
        sender.join(TIMEOUT)
        return delivered.is_set()

    # Closes the descriptor when another process holds the lock
    @staticmethod
    def _lock(fd: int) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt  # noqa: PLC0415

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl  # noqa: PLC0415

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False

        return True

    @staticmethod
    def _unlock(fd: int) -> None:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

        os.close(fd)

    def __enter__(self) -> "SingleInstance":
        if not self.acquire():
            msg = "Discord Profile Studio is already running"
            raise AlreadyRunningError(msg)

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
