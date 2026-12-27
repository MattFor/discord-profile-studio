import os
import secrets
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from io import BytesIO, RawIOBase
from pathlib import Path

import pytest

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import DiscordBusyError, DiscordUnavailableError
from discord_profile_studio.rpc import PresenceClient, ipc
from tests.conftest import DiscordIpc


def nothing_waiting(_: int) -> int:
    return 0


@pytest.fixture
def pipe_fds() -> Iterator[tuple[int, int]]:
    read_end, write_end = os.pipe()
    yield read_end, write_end
    os.close(write_end)


def read_in_thread(pipe: RawIOBase, size: int, seconds: float) -> object:
    outcome: list[object] = []

    def read() -> None:
        try:
            outcome.append(pipe.read(size))
        except OSError as e:
            outcome.append(e)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(seconds)
    return outcome[0] if outcome else None


@pytest.mark.posix
@pytest.mark.usefixtures("discord_ipc")
def test_a_socket_of_another_user_is_not_discord(monkeypatch: pytest.MonkeyPatch):
    assert ipc.is_discord_running()

    stranger = os.getuid() + 1
    monkeypatch.setattr(os, "getuid", lambda: stranger)

    assert not ipc.is_discord_running()


# A shell from SSH or cron has no XDG_RUNTIME_DIR
@pytest.mark.posix
def test_discord_is_found_without_the_runtime_variable(
    sock_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(sock_dir / "tmp"))
    monkeypatch.setattr(ipc, "RUNTIME_ROOT", str(sock_dir))
    folder = sock_dir / str(os.getuid())
    folder.mkdir()
    assert not ipc.is_discord_running()

    discord = DiscordIpc(folder / "discord-ipc-0")

    assert ipc.is_discord_running()
    discord.close()


@pytest.mark.posix
@pytest.mark.parametrize("folder", ["app/com.discordapp.Discord", "snap.discord"])
def test_a_sandboxed_discord_with_a_later_number_is_found(
    sock_dir: Path, monkeypatch: pytest.MonkeyPatch, folder: str
):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(sock_dir))
    monkeypatch.setattr(tempfile, "tempdir", str(sock_dir))
    assert not ipc.is_discord_running()

    (sock_dir / folder).mkdir(parents=True)
    discord = DiscordIpc(sock_dir / folder / "discord-ipc-3")

    assert ipc.is_discord_running()
    discord.close()


def test_timed_pipe_gives_up_when_nothing_arrives(
    pipe_fds: tuple[int, int], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(ipc, "TIMEOUT", 0.1)

    with ipc.TimedPipe(pipe_fds[0], nothing_waiting) as pipe:
        assert isinstance(read_in_thread(pipe, 4, 2), TimeoutError)


def test_timed_pipe_reads_once_data_is_waiting(pipe_fds: tuple[int, int]):
    os.write(pipe_fds[1], b"ready")
    checks = iter([0, 0, 5])

    with ipc.TimedPipe(pipe_fds[0], lambda _: next(checks)) as pipe:
        assert pipe.read(5) == b"ready"


def test_timed_pipe_reports_a_closed_pipe_at_once(
    pipe_fds: tuple[int, int], monkeypatch: pytest.MonkeyPatch
):
    def closed(_: int) -> int:
        raise BrokenPipeError

    monkeypatch.setattr(ipc, "TIMEOUT", 30)

    with ipc.TimedPipe(pipe_fds[0], closed) as pipe:
        assert isinstance(read_in_thread(pipe, 4, 2), BrokenPipeError)


# The server end of a local named pipe that stands in for Discord's
class DiscordPipe:
    def __init__(self) -> None:
        import _winapi  # noqa: PLC0415

        self.name: str = rf"\\.\pipe\dps-test-{os.getpid()}-{secrets.token_hex(4)}"
        # Byte mode, which is how a plain open() reads Discord's pipe
        self._handle: int | None = _winapi.CreateNamedPipe(
            self.name, _winapi.PIPE_ACCESS_DUPLEX, _winapi.PIPE_WAIT, 1, 4096, 4096, 0, _winapi.NULL
        )

    def write(self, data: bytes) -> None:
        import _winapi  # noqa: PLC0415

        assert self._handle is not None
        _winapi.WriteFile(self._handle, data)

    def close(self) -> None:
        import _winapi  # noqa: PLC0415

        if self._handle is not None:
            _winapi.CloseHandle(self._handle)
            self._handle = None


@pytest.fixture
def discord_pipe(monkeypatch: pytest.MonkeyPatch) -> Iterator[DiscordPipe]:
    server = DiscordPipe()
    monkeypatch.setattr(ipc, "candidate_sockets", lambda: [server.name])
    yield server
    server.close()


@pytest.mark.windows
@pytest.mark.usefixtures("discord_pipe")
def test_windows_pipe_gives_up_on_a_discord_that_never_answers(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ipc, "TIMEOUT", 0.2)

    with ipc.discover() as pipe:
        assert isinstance(read_in_thread(pipe, 8, 3), TimeoutError)


@pytest.mark.windows
@pytest.mark.usefixtures("discord_pipe")
def test_windows_pipe_gives_up_on_a_discord_that_never_reads(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ipc, "TIMEOUT", 0.5)
    started = time.monotonic()

    # More than the pipe holds
    with ipc.discover() as pipe, pytest.raises(OSError):  # noqa: PT011
        pipe.write(bytes(1 << 20))

    assert time.monotonic() - started < 5


@pytest.mark.windows
def test_windows_pipe_reads_what_discord_wrote(discord_pipe: DiscordPipe):
    with ipc.discover() as pipe:
        discord_pipe.write(b"hello")

        assert read_in_thread(pipe, 5, 3) == b"hello"


@pytest.mark.windows
def test_windows_pipe_reports_a_discord_that_closed_the_pipe(
    discord_pipe: DiscordPipe, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(ipc, "TIMEOUT", 30)

    with ipc.discover() as pipe:
        discord_pipe.close()

        assert isinstance(read_in_thread(pipe, 8, 3), OSError)


@pytest.mark.windows
@pytest.mark.usefixtures("discord_pipe")
def test_windows_presence_client_waits_in_line_for_a_discord_that_does_not_answer(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("discord_profile_studio.rpc.client.PROMPT", 0.2)
    client = PresenceClient("123")
    started = time.monotonic()

    for _ in range(2):
        with pytest.raises(DiscordBusyError):
            client.connect()

    assert time.monotonic() - started < 3
    assert not client.connected
    client.close()


@pytest.mark.skipif(sys.platform == "win32", reason="the pipes are named by the system")
def test_the_setting_picks_one_of_several_clients(sock_dir: Path, monkeypatch: pytest.MonkeyPatch):
    settings = config.defaults()
    monkeypatch.setattr(config, "load", lambda: settings)
    paths = [str(sock_dir / f"discord-ipc-{n}") for n in range(4)]
    monkeypatch.setattr(ipc, "candidate_sockets", lambda: paths)
    first, third = DiscordIpc(Path(paths[0])), DiscordIpc(Path(paths[2]))

    try:
        assert ipc.clients() == [1, 3]
        opened: list[str] = []
        monkeypatch.setattr(ipc, "_open", lambda path: opened.append(path) or BytesIO())

        for settings.discord_client in (0, 3):
            ipc.discover()

        assert opened == [paths[0], paths[2]]
    finally:
        first.close()
        third.close()

    monkeypatch.setattr(ipc, "candidate_sockets", list)

    with pytest.raises(DiscordUnavailableError, match="client 3 is not running"):
        ipc.discover()
