import contextlib
import errno
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from multiprocessing.connection import Client, answer_challenge
from pathlib import Path

import pytest

from discord_profile_studio.core.exceptions import AlreadyRunningError
from discord_profile_studio.system import single_instance
from discord_profile_studio.system.single_instance import Message, Request, SingleInstance

HOLD = """
import os, sys
from pathlib import Path
from discord_profile_studio.system.single_instance import SingleInstance

guard = SingleInstance(Path(sys.argv[1]))
assert guard.acquire()
print(os.getpid(), flush=True)
sys.stdin.read()
"""


@pytest.fixture
def lock(sock_dir: Path) -> Path:
    return sock_dir / "dps.lock"


@pytest.fixture
def first(lock: Path) -> Iterator[SingleInstance]:
    guard = SingleInstance(lock)
    assert guard.acquire()
    yield guard
    guard.release()


@pytest.fixture
def taken(first: SingleInstance) -> Iterator[list[Message]]:
    messages: list[Message] = []
    stop = threading.Event()

    def take() -> None:
        while not stop.wait(0.01):
            messages.extend(first.take_all())

    taker = threading.Thread(target=take, daemon=True)
    taker.start()
    yield messages
    stop.set()
    taker.join()


@pytest.mark.posix
def test_acquire_then_release_removes_the_socket(lock: Path):
    guard = SingleInstance(lock)

    assert guard.acquire()
    assert Path(guard.address).exists()

    guard.release()

    assert not guard.acquired
    assert not Path(guard.address).exists()


@pytest.mark.windows
def test_windows_uses_a_per_lock_named_pipe(lock: Path):
    guard = SingleInstance(lock)

    assert guard.address.startswith(r"\\.\pipe\discord-profile-studio-gui-")
    assert guard.acquire()
    guard.release()
    assert not guard.acquired


def test_a_second_acquire_fails_while_the_first_holds_the_lock(first: SingleInstance, lock: Path):
    assert first.acquired
    assert not SingleInstance(lock).acquire()


def test_the_lock_is_free_once_the_holder_releases_it(first: SingleInstance, lock: Path):
    first.release()

    with SingleInstance(lock) as second:
        assert second.acquired


def test_entering_while_another_holds_the_lock_raises(first: SingleInstance, lock: Path):
    assert first.acquired

    with pytest.raises(AlreadyRunningError), SingleInstance(lock):
        pass


def test_held_sees_a_lock_another_instance_holds(first: SingleInstance, lock: Path):
    assert first.acquired
    assert SingleInstance(lock).held()


def test_held_is_false_once_the_holder_releases_the_lock(first: SingleInstance, lock: Path):
    first.release()

    assert not SingleInstance(lock).held()

    with SingleInstance(lock) as second:
        assert second.acquired


def test_held_is_false_and_creates_nothing_when_no_instance_ever_ran(lock: Path):
    assert not SingleInstance(lock).held()
    assert not lock.exists()


def test_held_opens_no_listener_and_writes_no_key(lock: Path, monkeypatch: pytest.MonkeyPatch):
    def no_listener(*_: object, **_options: object) -> None:
        msg = "AF_UNIX path too long"
        raise OSError(msg)

    lock.touch()
    monkeypatch.setattr(single_instance, "Listener", no_listener)
    probe = SingleInstance(lock)

    assert not probe.held()
    assert not probe.key_path.exists()
    assert not probe.acquired


@pytest.mark.windows
def test_a_pipe_that_is_still_closing_is_waited_for(lock: Path, monkeypatch: pytest.MonkeyPatch):
    real, tries = single_instance.Listener, []

    def listen(address: str, backlog: int) -> single_instance.Listener:
        tries.append(address)

        if len(tries) < 3:
            raise PermissionError(errno.EACCES, "Access is denied")

        return real(address, backlog=backlog)

    monkeypatch.setattr(single_instance, "Listener", listen)

    with SingleInstance(lock) as guard:
        assert guard.acquired

    assert len(tries) == 3


# On Linux and macOS a refusal is final
@pytest.mark.posix
def test_a_refused_socket_raises_at_once_and_frees_the_lock(
    lock: Path, monkeypatch: pytest.MonkeyPatch
):
    tries: list[str] = []

    def refuse(address: str, backlog: int) -> None:
        tries.append(f"{address} {backlog}")
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(single_instance, "Listener", refuse)

    with pytest.raises(PermissionError):
        SingleInstance(lock).acquire()

    assert len(tries) == 1
    assert not SingleInstance(lock).held()


def test_a_killed_holder_frees_the_lock(lock: Path):
    holder = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", HOLD, str(lock)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    pid: int | None = None

    try:
        assert holder.stdout is not None
        pid = int(holder.stdout.readline().strip())
        assert not SingleInstance(lock).acquire()
    finally:
        if pid is not None and sys.platform == "win32":
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)

        holder.kill()
        holder.wait()

    guard = SingleInstance(lock)
    deadline = time.monotonic() + 5

    while not guard.acquire() and time.monotonic() < deadline:
        time.sleep(0.05)

    assert guard.acquired
    guard.release()


def test_notify_reaches_the_running_instance(taken: list[Message], lock: Path):
    assert SingleInstance(lock).notify_existing({"favourite": "Coding"})
    assert taken == [{"favourite": "Coding"}]


def test_a_request_nobody_takes_is_not_answered_and_dropped(
    first: SingleInstance,
    lock: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(single_instance, "ACK_TIMEOUT", 0.1)

    assert not SingleInstance(lock).notify_existing({"favourite": "Coding"})
    assert first.take_all() == []


def test_a_request_is_taken_once():
    request = Request({"favourite": "Coding"})

    assert request.take() == {"favourite": "Coding"}
    assert request.wait(0)


def test_a_request_dropped_after_its_wait_cannot_be_taken():
    request = Request({"favourite": "Coding"})

    assert not request.wait(0)
    assert request.take() is None


def test_a_message_that_is_not_an_object_is_ignored(taken: list[Message], lock: Path):
    sender = SingleInstance(lock)

    assert not sender.notify_existing(["not", "a", "dict"])  # pyright: ignore[reportArgumentType]
    assert sender.notify_existing({"favourite": None})
    assert taken == [{"favourite": None}]


def test_notify_with_nobody_running_returns_false(lock: Path):
    assert not SingleInstance(lock).notify_existing({"favourite": None})


def test_a_wrong_key_is_refused_and_the_listener_keeps_serving(
    first: SingleInstance,
    taken: list[Message],
    lock: Path,
):
    key = first.key_path.read_bytes()
    first.key_path.write_bytes(b"wrong")

    assert not SingleInstance(lock).notify_existing({"favourite": "Wrong"})

    first.key_path.write_bytes(key)

    assert SingleInstance(lock).notify_existing({"favourite": None})
    assert taken == [{"favourite": None}]


def test_an_oversized_handshake_does_not_stop_the_listener(
    first: SingleInstance,
    taken: list[Message],
    lock: Path,
):
    with Client(first.address) as malformed:
        malformed.send_bytes(b"x" * 300)

        assert SingleInstance(lock).notify_existing({"favourite": "Coding"})

    assert taken == [{"favourite": "Coding"}]


def test_a_client_that_never_answers_the_key_check_does_not_block_the_next(
    first: SingleInstance,
    taken: list[Message],
    lock: Path,
):
    with Client(first.address):
        assert SingleInstance(lock).notify_existing({"favourite": "Coding"})

    assert taken == [{"favourite": "Coding"}]


def test_a_client_that_never_sends_its_message_does_not_block_the_next(
    first: SingleInstance,
    taken: list[Message],
    lock: Path,
):
    with Client(first.address, authkey=first.key_path.read_bytes()):
        assert SingleInstance(lock).notify_existing({"favourite": "Coding"})

    assert taken == [{"favourite": "Coding"}]


def test_a_client_that_stays_silent_is_dropped_after_the_timeout(
    first: SingleInstance,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(single_instance, "READ_TIMEOUT", 0.2)

    with Client(first.address) as silent:
        assert silent.poll(1)
        silent.recv_bytes()  # The key check's challenge, left unanswered

        # Windows may report the closed pipe from poll itself
        with pytest.raises((EOFError, OSError)):  # noqa: PT012
            if silent.poll(2):
                silent.recv_bytes()


def test_the_steps_of_the_key_check_share_one_deadline(
    first: SingleInstance,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(single_instance, "READ_TIMEOUT", 1.0)

    with Client(first.address) as slow:
        time.sleep(0.6)
        answer_challenge(slow, first.key_path.read_bytes())

        with pytest.raises((EOFError, OSError)):  # noqa: PT012
            if slow.poll(0.8):
                slow.recv_bytes()


@pytest.mark.posix
def test_a_client_that_sends_a_part_of_a_message_is_dropped(first: SingleInstance):
    with socket.socket(socket.AF_UNIX) as partial:
        partial.settimeout(1)
        partial.connect(first.address)
        partial.sendall(b"\0")

        while partial.recv(1024):
            pass


def test_a_client_over_the_limit_is_closed_at_once(
    first: SingleInstance,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(single_instance, "MAX_SESSIONS", 1)

    with Client(first.address) as silent:
        assert silent.poll(1)

        # On Windows the pipe can close while the client still opens it
        with pytest.raises((EOFError, OSError)), Client(first.address) as refused:  # noqa: PT012
            if refused.poll(1):
                refused.recv_bytes()


def test_release_ends_a_session_that_is_still_open(first: SingleInstance, lock: Path):
    with Client(first.address) as silent:
        assert silent.poll(1)
        silent.recv_bytes()
        started = time.monotonic()

        first.release()

        assert time.monotonic() - started < 1

        with pytest.raises((EOFError, OSError)):  # noqa: PT012
            if silent.poll(0):
                silent.recv_bytes()

        with SingleInstance(lock) as second:
            assert second.acquired


def test_release_ends_the_listener_at_once(lock: Path):
    guard = SingleInstance(lock)
    assert guard.acquire()
    started = time.monotonic()

    guard.release()

    assert time.monotonic() - started < 1

    with SingleInstance(lock) as second:
        assert second.acquired


def test_a_broken_listener_is_retried_without_spinning(
    lock: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    accepts: list[float] = []

    class BrokenListener:
        def __init__(self, *_: object, **__: object) -> None:
            pass

        def accept(self) -> None:
            accepts.append(time.monotonic())
            msg = "broken listener"
            raise OSError(msg)

        def close(self) -> None:
            pass

    monkeypatch.setattr(single_instance, "Listener", BrokenListener)

    with SingleInstance(lock):
        time.sleep(0.5)

    assert 2 <= len(accepts) <= 20


def test_a_start_that_cannot_store_its_key_keeps_nobody_out(
    lock: Path, monkeypatch: pytest.MonkeyPatch
):
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    guard = SingleInstance(lock)

    with monkeypatch.context() as patched:
        patched.setattr(single_instance, "write_private", full)

        with pytest.raises(OSError, match="No space left"):
            guard.acquire()

    assert not guard.held()

    with SingleInstance(lock) as second:
        assert second.acquired


def test_release_frees_the_lock_and_the_key(first: SingleInstance, lock: Path):
    first.release()
    first.release()

    assert not first.key_path.exists()
    assert not SingleInstance(lock).notify_existing({"favourite": None})


@pytest.mark.posix
def test_notify_gives_up_on_a_holder_that_never_answers(
    lock: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(single_instance, "TIMEOUT", 0.2)
    guard = SingleInstance(lock)
    guard.key_path.write_bytes(b"key")

    with socket.socket(socket.AF_UNIX) as silent:
        silent.bind(guard.address)
        silent.listen()
        started = time.monotonic()

        assert not guard.notify_existing({"favourite": None})
        assert time.monotonic() - started < 1


@pytest.mark.posix
def test_a_socket_left_by_a_crash_is_replaced(lock: Path):
    guard = SingleInstance(lock)

    with socket.socket(socket.AF_UNIX) as dead:
        dead.bind(guard.address)

    # A busy computer can take a while to connect
    def answer() -> None:
        while not guard.take_all():
            time.sleep(0.01)

    with guard:
        threading.Thread(target=answer, daemon=True).start()
        assert SingleInstance(lock).notify_existing({"favourite": None})


def test_the_listener_queues_more_than_one_waiting_launch(
    lock: Path, monkeypatch: pytest.MonkeyPatch
):
    queues: list[int] = []
    real = single_instance.Listener

    def listener(address: str, backlog: int = 1) -> object:
        queues.append(backlog)
        return real(address, backlog=backlog)

    monkeypatch.setattr(single_instance, "Listener", listener)
    guard = SingleInstance(lock)

    assert guard.acquire()
    guard.release()

    assert queues == [single_instance.BACKLOG]
    assert single_instance.BACKLOG > 1
