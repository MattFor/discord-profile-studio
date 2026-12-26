import contextlib
import ctypes
import getpass
import hashlib
import json
import os
import secrets
import socket
import sys
import time
from collections.abc import Callable
from ctypes import wintypes
from multiprocessing import AuthenticationError
from multiprocessing.connection import (
    Client,
    Connection,
    Listener,
    answer_challenge,
    deliver_challenge,
)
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
# macOS refuses a connect at once when the queue of waiting ones is full
BACKLOG = 16
# Seconds the first waits for its window to take a request, well inside TIMEOUT so a request
# is either taken and answered or dropped before the sender retries
ACK_TIMEOUT = TIMEOUT / 2
ACK = b"taken"
# Seconds between accepts while the listener fails, so a broken one never spins, and between
# looks at a silent client, so a release ends its session soon
RETRY = 0.05
PIPE_WAIT = 2.0
# Seconds a connecting client gets for the whole key check and its message
READ_TIMEOUT = TIMEOUT
# Sessions at once; one more is closed right away and its launch tries again
MAX_SESSIONS = 8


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


# The key check reads through this, so a client that is too slow is dropped, and any at a release
class _TimedReads:
    def __init__(self, connection: "Connection[bytes, bytes]", stopped: Event) -> None:
        self._connection: Connection[bytes, bytes] = connection
        self._stopped: Event = stopped
        self._deadline: float = time.monotonic() + READ_TIMEOUT

        # Readable can mean a part of a message: the rest is then missing at once, not waited for.
        # A Windows pipe hands over whole messages only
        if sys.platform != "win32":
            os.set_blocking(connection.fileno(), False)

    def send_bytes(self, data: bytes) -> None:
        self._connection.send_bytes(data)

    def recv_bytes(self, maxlength: int | None = None) -> bytes:
        while time.monotonic() < self._deadline and not self._stopped.is_set():
            if self._connection.poll(RETRY):
                return self._connection.recv_bytes(maxlength)

        msg = "the client sent nothing in time"
        raise TimeoutError(msg)


# True once the window took the message of this client and the client was told so
def _answered(
    connection: "Connection[bytes, bytes]",
    key: bytes,
    handle: Callable[[Request], None],
    stopped: Event,
) -> bool:
    try:
        timed = cast("Connection[bytes, bytes]", cast("object", _TimedReads(connection, stopped)))
        # The same check, in the same order, as a Listener given the key
        deliver_challenge(timed, key)
        answer_challenge(timed, key)
        message: object = json.loads(timed.recv_bytes())

        if not isinstance(message, dict) or stopped.is_set():
            return False

        request = Request(cast("Message", message))
        handle(request)

        # Answered only once the window took it: a window that is quitting or stuck
        # stays silent, and the second launch retries until it can open its own
        if not request.wait(ACK_TIMEOUT):
            return False

        connection.send_bytes(ACK)
    except (AuthenticationError, OSError, EOFError, ValueError):
        return False  # A wrong key, a stall or a hang-up ends only this connection

    return True


# Closing alone leaves a Windows pipe in place until the client closes its end too, and the next
# launch could not make its own. Never after an answer: a client that has not read it would lose it
def _drop(connection: "Connection[bytes, bytes]") -> None:
    if sys.platform == "win32":
        ctypes.windll.kernel32.DisconnectNamedPipe(wintypes.HANDLE(connection.fileno()))

    connection.close()


def _session(
    connection: "Connection[bytes, bytes]",
    key: bytes,
    handle: Callable[[Request], None],
    stopped: Event,
) -> None:
    with connection:
        if not _answered(connection, key, handle, stopped):
            _drop(connection)


# Each connection gets its own thread, so a client that stalls holds up no other
def _serve(
    listener: Listener,
    key: bytes,
    handle: Callable[[Request], None],
    stopped: Event,
    sessions: list[Thread],
) -> None:
    while not stopped.is_set():
        try:
            connection = cast("Connection[bytes, bytes]", listener.accept())
        except OSError:
            stopped.wait(RETRY)
            continue

        if stopped.is_set():
            connection.close()
            return

        sessions[:] = [session for session in sessions if session.is_alive()]

        if len(sessions) >= MAX_SESSIONS:
            _drop(connection)
            continue

        session = Thread(
            target=_session,
            args=(connection, key, handle, stopped),
            daemon=True,
            name="dps-hand-off",
        )
        session.start()
        sessions.append(session)


class SingleInstance:
    _fd: int
    _listener: Listener
    _stopped: Event
    _thread: Thread
    _sessions: list[Thread]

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

            # Without a key here: _session runs the key check with a timeout
            listener = self._listen()
            write_private(self.key_path, key)
        except BaseException:
            if listener is not None:
                listener.close()

            # Nobody could reach this instance, so it must not keep others out either
            self._unlock(fd)
            raise

        self._fd = fd
        self._listener = listener
        self._stopped = Event()
        self._sessions = []
        self._thread = Thread(
            target=_serve,
            args=(listener, key, self.requests.put, self._stopped, self._sessions),
            daemon=True,
            name="dps-single-instance",
        )
        self._thread.start()
        self.acquired = True
        return True

    # Windows frees the lock of a killed process a moment before its pipe
    def _listen(self) -> Listener:
        deadline = time.monotonic() + PIPE_WAIT

        while True:
            try:
                return Listener(self.address, backlog=BACKLOG)
            except PermissionError:
                if sys.platform != "win32" or time.monotonic() >= deadline:
                    raise

            time.sleep(RETRY)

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

        # Stopped first, so no request is taken that nobody will handle
        self._stopped.set()

        if sys.platform != "win32":
            # Closing the socket does not end a waiting accept, a connection does
            with socket.socket(socket.AF_UNIX) as waker, contextlib.suppress(OSError):
                waker.settimeout(RETRY)
                waker.connect(self.address)

            self._thread.join(2.0)
            self._listener.close()
        else:
            # Let _serve exit before closing PipeListener so it cannot queue a fresh handle
            self._thread.join(0.02)

            if self._thread.is_alive():

                def wake() -> None:
                    with contextlib.suppress(OSError), Client(self.address):
                        pass

                waker = Thread(target=wake, daemon=True)
                waker.start()
                self._thread.join(2.0)
                self._listener.close()
                waker.join(1.0)
            else:
                self._listener.close()

        # Each one ends soon after the stop; the lock goes last, when nothing here is open any more
        for session in list(self._sessions):
            session.join(TIMEOUT)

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
