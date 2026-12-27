import _thread
import errno
import json
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from functools import partial
from multiprocessing.connection import Client
from pathlib import Path
from typing import Any, cast

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import config as config_cli, presence as presence_cli
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AlreadyRunningError, PlayerError, RpcError
from discord_profile_studio.models import Favourite, Presence
from discord_profile_studio.models.presence import ActivityType
from discord_profile_studio.players import PlayerPresence, Players, Track
from discord_profile_studio.rpc import background, control, ipc
from discord_profile_studio.rpc.background import BackgroundPresence, Shown, spawn
from discord_profile_studio.rpc.control import Message
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.conftest import DiscordIpc

runner = CliRunner()


def dps(*args: str) -> Result:
    return runner.invoke(app, list(args))


@pytest.fixture(autouse=True)
def repository(store: Path, monkeypatch: pytest.MonkeyPatch) -> FavouriteRepository:
    monkeypatch.setattr(presence_cli, "favourites_file", lambda: store)
    return FavouriteRepository(store)


@pytest.fixture
def saved(repository: FavouriteRepository, favourite: Favourite) -> Favourite:
    favourite.presence.client_id = "123456789012345678"
    repository.add(favourite)
    return favourite


@pytest.fixture
def channel(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(control, "runtime_dir", lambda: sock_dir)
    return sock_dir


@pytest.fixture
def broken_listener(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    accepts: list[float] = []

    class BrokenListener:
        address = "broken"

        def __init__(self, *_: object, **__: object) -> None:
            pass

        def accept(self) -> None:
            accepts.append(time.monotonic())
            msg = "broken listener"
            raise OSError(msg)

        def close(self) -> None:
            pass

    monkeypatch.setattr(control, "Listener", BrokenListener)
    return accepts


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "settings_file", lambda: path)
    monkeypatch.setattr(config_cli, "settings_file", lambda: path)
    return path


def wait_for_runner() -> Message:
    for _ in range(100):
        if (reply := control.ask({"cmd": "status"})) is not None:
            return reply

        time.sleep(0.05)

    pytest.fail("the presence runner never answered")


@contextmanager
def runner_of(name: str) -> Generator[list[Result]]:
    results: list[Result] = []
    thread = threading.Thread(
        target=lambda: results.append(dps("presence", "run", name)),
        daemon=True,
    )
    thread.start()

    try:
        yield results
    finally:
        control.ask({"cmd": "clear"})
        thread.join(5)


@pytest.mark.posix
@pytest.mark.usefixtures("channel", "saved")
def test_run_shows_the_favourite_until_cleared(
    discord_ipc: DiscordIpc,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    with runner_of("Coding") as results:
        assert wait_for_runner() == {"names": ["Coding"], "connected": True}
        assert background.last() == ["Coding"]
        assert discord_ipc.activities[-1]["details"] == "Writing tests"

        favourite.name, favourite.presence.details = "Docs", "Writing docs"
        repository.add(favourite)
        reply = control.ask({"cmd": "apply", "name": "Docs"})
        assert reply == {"name": "Docs", "shown": True, "replaced": ["Coding"]}
        assert discord_ipc.activities[-1]["details"] == "Writing docs"
        assert background.last() == ["Docs"]

        favourite.name, favourite.presence.activity_type = "Radio", ActivityType.LISTENING
        repository.add(favourite)
        reply = control.ask({"cmd": "apply", "name": "Radio"})
        assert reply == {"name": "Radio", "shown": True}
        assert background.last() == ["Docs", "Radio"]
        assert control.ask({"cmd": "clear", "name": "Docs"}) == {"names": ["Docs"]}
        assert control.ask({"cmd": "clear", "name": "Docs"}) == {"error": "'Docs' is not shown"}
        assert control.ask({"cmd": "apply", "name": "Missing"}) == {
            "error": "no favourite named 'Missing'",
        }
        assert control.ask({"cmd": "clear"}) == {"names": ["Radio"]}

    assert results[0].exit_code == 0, results[0].output
    assert control.ask({"cmd": "status"}) is None


@pytest.mark.usefixtures("channel", "saved", "no_discord")
def test_run_waits_for_discord():
    with runner_of("Coding") as results:
        assert wait_for_runner() == {"names": ["Coding"], "connected": False}

    assert "it shows once Discord is running" in " ".join(results[0].output.split())


@pytest.mark.posix
@pytest.mark.usefixtures("channel", "saved", "no_discord")
def test_a_waiting_run_shows_the_favourite_once_discord_starts(
    sock_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(presence_cli, "TICK", 0.01)
    monkeypatch.setattr("discord_profile_studio.rpc.presences.INTERVAL", 0.05)

    with runner_of("Coding"):
        assert wait_for_runner() == {"names": ["Coding"], "connected": False}
        time.sleep(0.2)
        discord = DiscordIpc(sock_dir / "discord-ipc-0")
        deadline = time.monotonic() + 5

        while not discord.activities and time.monotonic() < deadline:
            time.sleep(0.01)

        status = control.ask({"cmd": "status"})
        discord.close()

    assert status == {"names": ["Coding"], "connected": True}
    assert discord.activities[0]["details"] == "Writing tests"


@pytest.mark.usefixtures("channel", "saved", "no_discord")
def test_run_refuses_an_unknown_command_and_goes_on():
    with runner_of("Coding"):
        wait_for_runner()

        assert control.ask({"cmd": "dance"}) == {"error": "unknown command 'dance'"}
        assert control.ask({"cmd": "status"}) == {"names": ["Coding"], "connected": False}


@pytest.mark.posix
@pytest.mark.usefixtures("channel", "saved", "no_discord")
def test_an_ask_gives_up_on_a_runner_that_waits_for_a_silent_discord(
    sock_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(presence_cli, "REPLY_TIMEOUT", 0.05)
    monkeypatch.setattr(ipc, "TIMEOUT", 1.0)

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as silent:
        silent.bind(str(sock_dir / "discord-ipc-0"))
        silent.listen()

        with runner_of("Coding"):
            assert wait_for_runner() == {"error": "the running presence did not answer"}


# A shell starts its background jobs with Ctrl+C ignored, the tests too
@pytest.fixture
def ctrl_c() -> Iterator[None]:
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


@pytest.mark.usefixtures("channel", "saved", "no_discord", "ctrl_c")
def test_ctrl_c_ends_the_run_quietly(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(presence_cli, "TICK", 0.05)
    ended = threading.Event()
    cleared: list[Message | None] = []

    def interrupt() -> None:
        wait_for_runner()
        _thread.interrupt_main()

        if not ended.wait(5):
            cleared.append(control.ask({"cmd": "clear"}))

    threading.Thread(target=interrupt, daemon=True).start()
    result = dps("presence", "run", "Coding")
    ended.set()

    assert result.exit_code == 0, result.output
    assert cleared == []
    assert not control.running()


@pytest.mark.usefixtures("channel", "saved")
def test_run_fails_with_a_message_when_it_cannot_listen(monkeypatch: pytest.MonkeyPatch):
    def broken(*_: object, **__: object) -> object:
        msg = "pipe busy"
        raise OSError(msg)

    monkeypatch.setattr(control, "Listener", broken)

    result = dps("presence", "run", "Coding")

    assert result.exit_code == 1
    assert "could not listen for other dps commands: pipe busy" in result.stderr


@pytest.mark.usefixtures("channel", "no_discord")
@pytest.mark.parametrize(
    ("client_id", "problem"),
    [("", "enter the client ID"), ("123", "expected 17 to 20 digits")],
)
@pytest.mark.parametrize("command", ["run", "apply"])
def test_showing_needs_a_whole_client_id(
    repository: FavouriteRepository,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    client_id: str,
    problem: str,
):
    monkeypatch.setattr(background, "spawn", pytest.fail)
    repository.add(Favourite(name="Bare", presence=Presence(client_id=client_id)))

    result = dps("presence", command, "Bare")

    assert result.exit_code == 1
    assert problem in result.output
    assert "--client-id" in result.output
    assert control.ask({"cmd": "status"}) is None


@pytest.mark.posix
def test_pipe_answers_each_line_and_ends_with_the_input(
    repository: FavouriteRepository, favourite: Favourite, discord_ipc: DiscordIpc
):
    favourite.presence.client_id = "123456789012345678"
    repository.add(favourite)
    show = {"cmd": "show", "favourite": "Coding", "presence": {"state": "日本語"}}
    lines = [json.dumps(show, ensure_ascii=False), "", "{oops", '{"cmd": "clear"}']

    result = runner.invoke(app, ["presence", "pipe"], input="\n".join(lines).encode())

    assert result.exit_code == 0, result.output
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert replies[0] == {"shown": True}
    assert replies[1]["error"].startswith("not valid JSON")
    assert replies[2:] == [{"shown": False}]
    assert discord_ipc.activities[-1]["state"] == "日本語"


class FakePlayers(Players):
    def tracks(self) -> dict[str, Track]:
        return {
            "vlc": Track("VLC", "[b]Song", "Band", position=30, length=200),
            "mpv": Track("mpv", playing=False),
        }

    def close(self) -> None:
        pass


def test_players_lists_what_is_open_without_discord(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(presence_cli, "connect", FakePlayers)
    monkeypatch.setattr(presence_cli, "PlayerPresence", pytest.fail)

    assert dps("presence", "players", "--list").output.splitlines() == [
        "VLC: '[b]Song' by Band",
        "mpv: 'mpv', paused",
    ]


def test_players_says_when_nothing_plays(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(FakePlayers, "tracks", lambda _: {})
    monkeypatch.setattr(presence_cli, "connect", FakePlayers)

    assert dps("presence", "players", "--list").output == "Nothing plays\n"


def test_players_needs_a_favourite():
    assert "or use --list" in dps("presence", "players").output
    assert "Nowhere" in dps("presence", "players", "Nowhere").output


@pytest.mark.posix
@pytest.mark.usefixtures("saved", "ctrl_c")
def test_players_shows_the_track_until_ctrl_c(
    discord_ipc: DiscordIpc, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(presence_cli, "TICK", 0.05)
    monkeypatch.setattr(
        presence_cli, "PlayerPresence", partial(PlayerPresence, players=FakePlayers)
    )

    def interrupt() -> None:
        while not discord_ipc.activities:
            time.sleep(0.01)

        time.sleep(0.2)
        _thread.interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()
    result = dps("presence", "players", "Coding")

    assert result.exit_code == 0, result.output
    assert "Showing '[b]Song' by Band, from VLC" in result.output
    assert discord_ipc.activities[0]["state"] == "Band"


@pytest.mark.usefixtures("saved", "no_discord")
def test_players_ends_with_the_problem_that_ended_it(monkeypatch: pytest.MonkeyPatch):
    def broken() -> Players:
        msg = "no D-Bus session"
        raise PlayerError(msg)

    monkeypatch.setattr(presence_cli, "TICK", 0.05)
    monkeypatch.setattr(presence_cli, "PlayerPresence", partial(PlayerPresence, players=broken))
    result = dps("presence", "players", "Coding")

    assert result.exit_code == 1
    assert "no D-Bus session" in result.stderr


@pytest.mark.usefixtures("channel")
def test_run_refuses_a_second_runner_without_breaking_the_first():
    listener = control.listen(lambda _: {"name": "Coding", "connected": True})
    key = control.key_file().read_bytes()

    try:
        result = dps("presence", "run", "Coding")
        assert control.key_file().read_bytes() == key
        assert control.ask({"cmd": "status"}) == {"name": "Coding", "connected": True}
    finally:
        listener.close()

    assert result.exit_code == 1
    assert "already running" in result.output


@pytest.mark.usefixtures("channel")
def test_listen_refuses_concurrent_bind_and_preserves_existing_key():
    with control.listen(lambda _: {"name": "Coding", "connected": True}):
        key = control.key_file().read_bytes()

        with pytest.raises(AlreadyRunningError):
            control.listen(lambda _: {"name": "Other", "connected": False})

        assert control.key_file().read_bytes() == key
        assert control.ask({"cmd": "status"}) == {"name": "Coding", "connected": True}


@pytest.mark.usefixtures("channel")
def test_listen_binds_before_writing_the_key(monkeypatch: pytest.MonkeyPatch):
    control.key_file().write_bytes(b"old-key")

    def broken(*_: object, **__: object) -> object:
        msg = "pipe busy"
        raise OSError(msg)

    monkeypatch.setattr(control, "Listener", broken)

    with pytest.raises(OSError, match="pipe busy"):
        control.listen(lambda _: {})

    assert control.key_file().read_bytes() == b"old-key"
    assert not control.running()


@pytest.mark.usefixtures("channel")
def test_a_runner_that_cannot_store_its_key_frees_the_lock_for_the_next(
    monkeypatch: pytest.MonkeyPatch,
):
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(control, "write_private", full)

        with pytest.raises(OSError, match="No space left"):
            control.listen(lambda _: {})

    assert not control.running()

    with control.listen(lambda _: {"name": "Coding"}):
        assert control.ask({"cmd": "status"}) == {"name": "Coding"}


@pytest.mark.usefixtures("channel")
def test_closing_a_runner_frees_its_lock_at_once():
    with control.listen(lambda _: {}):
        assert control.running()
        closing = time.monotonic()

    assert time.monotonic() - closing < 1
    assert not control.running()


@pytest.mark.usefixtures("channel")
def test_closing_a_runner_again_leaves_the_next_one_alone():
    first = control.listen(lambda _: {"name": "First"})
    first.close()

    with control.listen(lambda _: {"name": "Second"}):
        first.close()

        assert control.running()
        assert control.ask({"cmd": "status"}) == {"name": "Second"}


@pytest.mark.usefixtures("channel")
def test_listen_refuses_while_a_runner_without_the_lock_answers(
    channel: Path, monkeypatch: pytest.MonkeyPatch
):
    with monkeypatch.context() as patched:
        patched.setattr(control, "lock_file", lambda: channel / "none.lock")
        older = control.listen(lambda _: {"name": "Older"})

    with older:
        with pytest.raises(AlreadyRunningError):
            control.listen(lambda _: {"name": "Newer"})

        assert control.ask({"cmd": "status"}) == {"name": "Older"}
        assert not control.running()


@pytest.mark.usefixtures("channel")
@pytest.mark.parametrize("request_", [b"{oops", b"[]", b'"status"', b"null"])
def test_a_request_that_is_no_object_does_not_stop_the_runner(request_: bytes):
    replies: list[Message | None] = []
    asker = threading.Thread(
        target=lambda: replies.append(control.ask({"cmd": "status"})),
        daemon=True,
    )

    with (
        control.listen(lambda message: {"name": "Coding"} if message.get("cmd") else {}),
        Client(control.address(), authkey=control.key_file().read_bytes()) as connection,
    ):
        connection.send_bytes(request_)
        asker.start()
        asker.join(5)

    assert replies == [{"name": "Coding"}]


@pytest.mark.usefixtures("channel")
def test_status_and_clear_talk_to_the_runner():
    listener = control.listen(lambda _: {"names": ["[x] Coding", "Radio"], "connected": False})

    try:
        status = dps("presence", "status")
        clear = dps("presence", "clear")
    finally:
        listener.close()

    assert "Showing '[x] Coding', 'Radio', waiting for Discord" in status.output
    assert "Cleared '[x] Coding', 'Radio'" in clear.output


@pytest.mark.usefixtures("channel")
def test_status_json_holds_what_the_text_shows():
    listener = control.listen(lambda _: {"names": ["[x] Coding", "Radio"], "connected": False})

    try:
        result = dps("presence", "status", "--json")
    finally:
        listener.close()

    data = json.loads(result.output)
    assert data["running"] is True
    assert data["names"] == ["[x] Coding", "Radio"]
    assert data["connected"] is False
    assert isinstance(data["discord_running"], bool)


@pytest.mark.usefixtures("channel")
def test_status_json_without_a_runner(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(presence_cli, "is_discord_running", lambda: True)

    data = json.loads(dps("presence", "status", "--json").output)

    assert data == {"running": False, "names": [], "connected": None, "discord_running": True}


@pytest.mark.usefixtures("channel")
@pytest.mark.parametrize("command", ["status", "clear"])
def test_status_and_clear_fail_when_the_runner_replies_with_an_error(command: str):
    with control.listen(lambda _: {"error": "the running presence did not answer"}):
        result = dps("presence", command)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "the running presence did not answer" in result.output


@pytest.mark.usefixtures("channel")
def test_an_oversized_handshake_does_not_stop_the_runner_listener():
    replies: list[Message | None] = []
    asker = threading.Thread(
        target=lambda: replies.append(control.ask({"cmd": "status"})),
        daemon=True,
    )

    with (
        control.listen(lambda _: {"name": "Coding", "connected": True}),
        Client(control.address()) as malformed,
    ):
        malformed.send_bytes(b"x" * 300)
        asker.start()
        asker.join(5)

    assert replies == [{"name": "Coding", "connected": True}]


@pytest.mark.usefixtures("channel")
def test_asks_wait_while_the_runner_answers_another():
    answering = threading.Event()
    release = threading.Event()

    def handle(_: Message) -> Message:
        answering.set()
        release.wait(5)
        return {"name": "Coding", "connected": True}

    replies: list[Message | None] = []
    askers = [
        threading.Thread(target=lambda: replies.append(control.ask({"cmd": "status"})), daemon=True)
        for _ in range(3)
    ]

    with control.listen(handle):
        askers[0].start()
        assert answering.wait(5)

        # Two more queue up behind the one being answered
        for asker in askers[1:]:
            asker.start()

        time.sleep(0.3)
        release.set()

        for asker in askers:
            asker.join(10)

    assert replies == [{"name": "Coding", "connected": True}] * 3


@pytest.mark.usefixtures("channel")
def test_a_broken_runner_listener_is_retried_without_spinning(broken_listener: list[float]):
    with control.listen(lambda _: {}):
        time.sleep(0.5)

    assert 2 <= len(broken_listener) <= 20


@pytest.mark.windows
def test_the_background_runner_is_spawned_without_a_console_window(
    monkeypatch: pytest.MonkeyPatch,
):
    options: dict[str, Any] = {}
    monkeypatch.setattr(subprocess, "Popen", lambda _, **given: options.update(given))

    spawn("Coding")

    assert options["creationflags"] == (
        subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    )


@pytest.mark.usefixtures("channel", "no_discord")
def test_status_and_clear_without_a_runner():
    assert "No presence is running, Discord is not running" in dps("presence", "status").output
    assert "No presence is running" in dps("presence", "clear").output


@pytest.mark.posix
@pytest.mark.usefixtures("channel")
def test_a_socket_left_by_a_crash_is_replaced(channel: Path):
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(control.address())
    stale.close()

    listener = control.listen(lambda message: {"echo": message})

    try:
        assert control.ask({"cmd": "status"}) == {"echo": {"cmd": "status"}}
    finally:
        listener.close()

    assert channel.is_dir()


class FakeProcess:
    def __init__(self, code: int | None) -> None:
        self.code = code

    def wait(self, timeout: float) -> int:
        if self.code is None:
            raise subprocess.TimeoutExpired(cmd=["dps"], timeout=timeout)

        return self.code

    def poll(self) -> int | None:
        return self.code


@pytest.mark.usefixtures("channel", "saved")
@pytest.mark.parametrize(
    ("code", "exit_code", "message"),
    [(None, 0, "in the background"), (1, 1, "stopped right away")],
)
def test_apply_without_a_runner_starts_one(
    monkeypatch: pytest.MonkeyPatch,
    code: int | None,
    exit_code: int,
    message: str,
):
    spawned: list[str] = []

    def spawn(name: str) -> FakeProcess:
        spawned.append(name)
        return FakeProcess(code)

    monkeypatch.setattr(background, "spawn", spawn)

    result = dps("presence", "apply", "Coding")

    assert result.exit_code == exit_code, result.output
    assert message in result.output
    assert spawned == ["Coding"]


@pytest.mark.usefixtures("channel", "saved")
def test_apply_warns_when_the_new_runner_waits_for_discord(monkeypatch: pytest.MonkeyPatch):
    runners: list[control.Server] = []

    def spawn(name: str) -> FakeProcess:
        runners.append(control.listen(lambda _: {"name": name, "connected": False}))
        return FakeProcess(None)

    monkeypatch.setattr(background, "spawn", spawn)

    try:
        result = dps("presence", "apply", "Coding")
    finally:
        for server in runners:
            server.close()

    assert result.exit_code == 0, result.output
    assert "in the background" in result.stdout
    assert "Discord is not running" in result.stderr


@pytest.mark.usefixtures("channel")
def test_apply_does_not_start_a_runner_for_a_missing_favourite(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(background, "spawn", pytest.fail)

    result = dps("presence", "apply", "Missing")

    assert result.exit_code == 1
    assert "no favourite named 'Missing'" in result.output


@pytest.mark.usefixtures("channel")
def test_apply_hands_off_to_the_runner(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(background, "spawn", pytest.fail)
    listener = control.listen(lambda message: {"name": message["name"]})

    try:
        result = dps("presence", "apply", "Coding")
    finally:
        listener.close()

    assert result.exit_code == 0, result.output
    assert "Showing 'Coding'" in result.output


@pytest.mark.usefixtures("channel", "saved")
def test_concurrent_apply_hands_off_when_a_winning_runner_takes_the_lock(
    monkeypatch: pytest.MonkeyPatch,
):
    listener_holder: list[control.Server] = []

    def spawn_loser(_name: str) -> FakeProcess:
        listener_holder.append(control.listen(lambda message: {"name": message["name"]}))
        return FakeProcess(1)

    monkeypatch.setattr(background, "spawn", spawn_loser)

    try:
        result = dps("presence", "apply", "Coding")
    finally:
        for server in listener_holder:
            server.close()

    assert result.exit_code == 0, result.output
    assert "Showing 'Coding'" in result.output


@pytest.mark.usefixtures("channel")
def test_background_presence_hands_off_after_losing_startup_race():
    listener_holder: list[control.Server] = []

    def spawn_loser(_name: str) -> Any:
        listener_holder.append(control.listen(lambda message: {"name": message["name"]}))
        return FakeProcess(1)

    background = BackgroundPresence(ask=control.ask, start=spawn_loser, startup=0.5)

    try:
        shown = background.show("Coding")
    finally:
        for server in listener_holder:
            server.close()

    assert shown.name == "Coding"
    assert shown.started is False


def test_background_presence_waits_for_a_winner_that_does_not_answer_yet(
    monkeypatch: pytest.MonkeyPatch,
):
    replies: Iterator[Message | None] = iter([None, None, None, {"name": "Coding"}])
    monkeypatch.setattr(control, "running", lambda: True)
    background = BackgroundPresence(lambda _: next(replies), lambda _: cast("Any", FakeProcess(1)))

    assert background.show("Coding") == Shown("Coding")


def test_background_presence_reports_the_refusal_of_the_winner():
    replies: Iterator[Message | None] = iter([None, {"error": "Invalid Client ID"}])
    background = BackgroundPresence(lambda _: next(replies), lambda _: cast("Any", FakeProcess(1)))

    with pytest.raises(RpcError, match="Invalid Client ID"):
        background.show("Coding")


@pytest.mark.usefixtures("channel")
def test_two_concurrent_runner_processes_leave_only_one_reachable_runner(channel: Path):
    script = """
import sys
from pathlib import Path
from threading import Event
from discord_profile_studio.core.exceptions import AlreadyRunningError
from discord_profile_studio.rpc import control

runtime = Path(sys.argv[1])
name = sys.argv[2]
control.runtime_dir = lambda: runtime
done = Event()

def handle(message):
    if message.get("cmd") == "clear":
        done.set()
        return {"name": name}
    return {"name": name, "connected": False}

try:
    server = control.listen(handle)
except AlreadyRunningError:
    sys.exit(2)

print("won", name, flush=True)
try:
    done.wait(15)
finally:
    server.close()
"""
    first = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script, str(channel), "First"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    second = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script, str(channel), "Second"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        status = wait_for_runner()
        assert status["name"] in {"First", "Second"}
        deadline = time.monotonic() + 5
        while first.poll() is None and second.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)

        codes = [first.poll(), second.poll()]
        assert codes.count(2) == 1
        assert codes.count(None) == 1
        assert control.ask({"cmd": "clear"}) == {"name": status["name"]}
        assert first.wait(5) in {0, 2}
        assert second.wait(5) in {0, 2}
        assert {first.returncode, second.returncode} == {0, 2}
    finally:
        for proc in (first, second):
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    assert not control.running()
    assert control.ask({"cmd": "status"}) is None


def test_config_show_prints_the_defaults(settings: Path):
    result = dps("config", "show")

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == config.to_dict(config.defaults())
    assert not settings.exists()


@pytest.mark.parametrize(
    ("key", "value", "stored"),
    [
        ("autostart", "yes", True),
        ("close_to_tray", "OFF", False),
        ("hover_preview_delay_ms", "250", 250),
        ("theme", "light", "light"),
        ("accent", "#EA580C", "#ea580c"),
        ("accent", "ea580c", "#ea580c"),
        ("accent", " ", ""),
    ],
)
def test_config_set_stores_typed_values(settings: Path, key: str, value: str, stored: object):
    result = dps("config", "set", key, value)

    assert result.exit_code == 0, result.output
    assert json.loads(settings.read_text())[key] == stored


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("colour", "red", "unknown setting 'colour'"),
        ("autostart", "maybe", "takes true or false"),
        ("hover_preview_delay_ms", "soon", "takes a whole number"),
        ("token_backend", "floppy", "floppy"),
        ("accent", "purple", "purple"),
        ("accent", "#1234567", "1234567"),
    ],
)
def test_config_set_rejects_bad_input(settings: Path, key: str, value: str, message: str):
    result = dps("config", "set", key, value)

    assert result.exit_code == 1
    assert message in result.output
    assert not settings.exists()


@pytest.mark.parametrize("contents", [b"{broken", b"[]", b"\xff\xfe\x00"])
@pytest.mark.parametrize("command", [("show",), ("set", "theme", "light")])
def test_config_fails_with_a_message_and_keeps_settings_it_cannot_read(
    settings: Path, contents: bytes, command: tuple[str, ...]
):
    settings.write_bytes(contents)

    result = dps("config", *command)

    assert result.exit_code == 1
    assert str(settings) in result.stderr
    assert settings.read_bytes() == contents


def test_config_completes_the_names_of_settings():
    env = {"_DPS_COMPLETE": "complete_bash", "COMP_WORDS": "dps config set auto", "COMP_CWORD": "3"}

    result = runner.invoke(app, [], env=env, prog_name="dps")

    assert result.stdout.split() == ["autoconnect", "autostart"]


def test_config_path_prints_the_settings_file(settings: Path):
    assert dps("config", "path").output.strip() == str(settings)
