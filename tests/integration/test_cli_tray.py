from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import tray as tray_cli
from discord_profile_studio.rpc.background import Status
from discord_profile_studio.system import single_instance
from discord_profile_studio.system.single_instance import SingleInstance

runner = CliRunner()


def dps(*args: str) -> Result:
    return runner.invoke(app, list(args))


class FakePresence:
    shown: Status | None = None

    def status(self) -> Status | None:
        return self.shown


@pytest.fixture
def lock(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = sock_dir / "gui.lock"
    monkeypatch.setattr(tray_cli, "lock_file", lambda: path)
    return path


@pytest.fixture
def presence(monkeypatch: pytest.MonkeyPatch) -> FakePresence:
    fake = FakePresence()
    monkeypatch.setattr(tray_cli, "BackgroundPresence", lambda: fake)
    return fake


@pytest.fixture
def launches(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(tray_cli.gui, "launch", lambda **kwargs: calls.append(kwargs))
    return calls


def test_run_opens_the_studio_hidden_in_the_tray(launches: list[dict[str, Any]]):
    result = dps("tray", "run")

    assert result.exit_code == 0
    assert launches == [{"favourite": None, "minimized": True, "tray": True}]


def test_run_passes_the_favourite_on(launches: list[dict[str, Any]]):
    dps("tray", "run", "--favourite", "Coding")

    assert launches[0]["favourite"] == "Coding"


@pytest.mark.usefixtures("lock", "presence")
def test_status_reports_nothing_running():
    result = dps("tray", "status")

    assert result.exit_code == 0
    assert "Studio is not running, no presence is running" in result.stdout


def test_status_reports_a_running_studio_and_its_presence(lock: Path, presence: FakePresence):
    presence.shown = Status(("Coding",), connected=True)

    with SingleInstance(lock):
        result = dps("tray", "status")

    assert result.exit_code == 0
    assert "Studio is running, showing 'Coding', connected to Discord" in result.stdout


@pytest.mark.usefixtures("lock")
def test_status_reports_a_presence_waiting_for_discord(presence: FakePresence):
    presence.shown = Status(("Coding",), connected=False)

    assert "waiting for Discord" in dps("tray", "status").stdout


@pytest.mark.usefixtures("lock", "presence")
def test_status_leaves_the_lock_free_for_the_studio(lock: Path):
    dps("tray", "status")

    guard = SingleInstance(lock)
    assert guard.acquire()
    guard.release()


@pytest.mark.usefixtures("presence")
def test_status_opens_no_hand_off_listener(lock: Path, monkeypatch: pytest.MonkeyPatch):
    def no_listener(*_: object, **_options: object) -> None:
        msg = "AF_UNIX path too long"
        raise OSError(msg)

    lock.touch()
    monkeypatch.setattr(single_instance, "Listener", no_listener)

    result = dps("tray", "status")

    assert result.exit_code == 0, result.output
    assert "Studio is not running" in result.stdout
    assert not lock.with_suffix(".key").exists()


@pytest.mark.posix
@pytest.mark.usefixtures("presence")
def test_status_works_with_a_lock_path_too_long_for_a_socket(
    sock_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    lock = sock_dir / ("x" * 120 + ".lock")
    lock.touch()
    monkeypatch.setattr(tray_cli, "lock_file", lambda: lock)

    result = dps("tray", "status")

    assert result.exit_code == 0, result.output
    assert "Studio is not running" in result.stdout


@pytest.mark.usefixtures("lock", "presence")
def test_status_reports_an_unreadable_lock_as_unknown(monkeypatch: pytest.MonkeyPatch):
    def unreadable(_: SingleInstance) -> bool:
        msg = "Permission denied"
        raise PermissionError(msg)

    monkeypatch.setattr(SingleInstance, "held", unreadable, raising=False)

    result = dps("tray", "status")

    assert result.exit_code == 0, result.output
    assert "Studio state is unknown, no presence is running" in result.stdout


def test_tray_help_no_longer_says_unavailable():
    assert "Not available yet" not in dps("--help").stdout
