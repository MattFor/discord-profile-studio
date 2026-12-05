import json
import socket
import subprocess
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import config as config_cli, presence as presence_cli
from discord_profile_studio.core import config
from discord_profile_studio.models import Favourite
from discord_profile_studio.rpc import control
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
    favourite.presence.client_id = "123"
    repository.add(favourite)
    return favourite


@pytest.fixture
def channel(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(control, "runtime_dir", lambda: sock_dir)
    return sock_dir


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
        assert wait_for_runner() == {"name": "Coding", "connected": True}
        assert discord_ipc.activities[-1]["details"] == "Writing tests"

        favourite.name, favourite.presence.details = "Docs", "Writing docs"
        repository.add(favourite)
        assert control.ask({"cmd": "apply", "name": "Docs"}) == {"name": "Docs"}
        assert discord_ipc.activities[-1]["details"] == "Writing docs"
        assert control.ask({"cmd": "apply", "name": "Missing"}) == {
            "error": "no favourite named 'Missing'",
        }
        assert control.ask({"cmd": "clear"}) == {"name": "Docs"}

    assert results[0].exit_code == 0, results[0].output
    assert control.ask({"cmd": "status"}) is None


@pytest.mark.posix
@pytest.mark.usefixtures("channel", "saved", "no_discord")
def test_run_waits_for_discord():
    with runner_of("Coding") as results:
        assert wait_for_runner() == {"name": "Coding", "connected": False}

    assert "it shows once Discord is running" in " ".join(results[0].output.split())


@pytest.mark.posix
@pytest.mark.usefixtures("channel", "discord_ipc")
def test_run_fails_on_a_favourite_without_a_client_id(repository: FavouriteRepository):
    repository.add(Favourite(name="Blank"))

    result = dps("presence", "run", "Blank")

    assert result.exit_code == 1
    assert "has no client ID" in result.output
    assert control.ask({"cmd": "status"}) is None


@pytest.mark.posix
@pytest.mark.usefixtures("channel")
def test_run_refuses_a_second_runner():
    listener = control.listen(lambda _: {"name": "Coding", "connected": True})

    try:
        result = dps("presence", "run", "Coding")
    finally:
        listener.close()

    assert result.exit_code == 1
    assert "already running" in result.output


@pytest.mark.posix
@pytest.mark.usefixtures("channel")
def test_status_and_clear_talk_to_the_runner():
    listener = control.listen(lambda _: {"name": "[x] Coding", "connected": False})

    try:
        status = dps("presence", "status")
        clear = dps("presence", "clear")
    finally:
        listener.close()

    assert "Showing '[x] Coding', waiting for Discord" in status.output
    assert "Cleared '[x] Coding'" in clear.output


@pytest.mark.posix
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

    monkeypatch.setattr(presence_cli, "_spawn", spawn)

    result = dps("presence", "apply", "Coding")

    assert result.exit_code == exit_code, result.output
    assert message in result.output
    assert spawned == ["Coding"]


@pytest.mark.usefixtures("channel")
def test_apply_does_not_start_a_runner_for_a_missing_favourite(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(presence_cli, "_spawn", pytest.fail)

    result = dps("presence", "apply", "Missing")

    assert result.exit_code == 1
    assert "no favourite named 'Missing'" in result.output


@pytest.mark.posix
@pytest.mark.usefixtures("channel")
def test_apply_hands_off_to_the_runner(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(presence_cli, "_spawn", pytest.fail)
    listener = control.listen(lambda message: {"name": message["name"]})

    try:
        result = dps("presence", "apply", "Coding")
    finally:
        listener.close()

    assert result.exit_code == 0, result.output
    assert "Showing 'Coding'" in result.output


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
    ],
)
def test_config_set_rejects_bad_input(settings: Path, key: str, value: str, message: str):
    result = dps("config", "set", key, value)

    assert result.exit_code == 1
    assert message in result.output
    assert not settings.exists()


def test_config_path_prints_the_settings_file(settings: Path):
    assert dps("config", "path").output.strip() == str(settings)
