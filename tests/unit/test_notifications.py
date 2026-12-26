import subprocess
from pathlib import Path
from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.system import notifications
from discord_profile_studio.system.launcher import APP_ID


class Ran:
    def __init__(self, returncode: int = 0, error: Exception | None = None) -> None:
        self.returncode = returncode
        self.error = error
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        self.commands.append(command)

        if self.error is not None:
            raise self.error

        return subprocess.CompletedProcess(command, self.returncode, b"", b"no daemon")


def tools(monkeypatch: pytest.MonkeyPatch, platform: str, *found: str) -> Ran:
    ran = Ran()
    monkeypatch.setattr(notifications.sys, "platform", platform)
    monkeypatch.setattr(
        notifications.shutil, "which", lambda name: f"/bin/{name}" if name in found else None
    )
    monkeypatch.setattr(notifications.subprocess, "run", ran)
    return ran


def test_linux_uses_notify_send(monkeypatch: pytest.MonkeyPatch):
    ran = tools(monkeypatch, "linux", "notify-send", "gdbus")

    assert notifications.supported()
    assert notifications.notify("Title", "-n not an option")

    assert ran.commands == [
        [
            "/bin/notify-send",
            f"--app-name={notifications.APP_NAME}",
            "--",
            "Title",
            "-n not an option",
        ]
    ]


def test_linux_falls_back_to_gdbus(monkeypatch: pytest.MonkeyPatch):
    ran = tools(monkeypatch, "linux", "gdbus")

    assert notifications.notify("Title", "Text")

    [command] = ran.commands
    assert command[:2] == ["/bin/gdbus", "call"]
    assert "Title" in command
    assert "Text" in command


def test_macos_passes_the_text_as_arguments_not_script(monkeypatch: pytest.MonkeyPatch):
    ran = tools(monkeypatch, "darwin", "osascript")

    assert notifications.notify('Ti"tle', 'say "hi"')

    [command] = ran.commands
    assert command[0] == "/bin/osascript"
    assert command[-2:] == ['Ti"tle', 'say "hi"']
    assert not any('say "hi"' in part for part in command[:-2])


@pytest.mark.parametrize("served", [True, False])
def test_macos_asks_osascript_only_when_its_own_service_refuses(
    monkeypatch: pytest.MonkeyPatch, *, served: bool
):
    ran = tools(monkeypatch, "darwin", "osascript")
    monkeypatch.setattr(notifications, "_own_notification", lambda *_: served)

    assert notifications.notify("Title", "Text")
    assert len(ran.commands) == (0 if served else 1)


# macOS would store a refusal, which counts as the answer of the user from then on
@pytest.mark.macos
def test_macos_service_is_not_asked_by_an_unsigned_program(mocker: MockerFixture, tmp_path: Path):
    from discord_profile_studio.system import user_notifications  # noqa: PLC0415

    bundle = mocker.patch.object(user_notifications, "NSBundle").mainBundle.return_value
    bundle.bundleIdentifier.return_value = APP_ID
    bundle.bundlePath.return_value = str(tmp_path)
    service = mocker.patch.object(user_notifications, "Service")

    assert not user_notifications.notify("Title", "Text")
    assert not service.mock_calls

    (tmp_path / "Contents/_CodeSignature").mkdir(parents=True)

    assert user_notifications.notify("Title", "Text")


def test_windows_has_no_notifications(monkeypatch: pytest.MonkeyPatch):
    ran = tools(monkeypatch, "win32", "powershell")

    assert not notifications.supported()
    assert not notifications.notify("Title", "Text")
    assert ran.commands == []


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_no_tool_means_no_notification(monkeypatch: pytest.MonkeyPatch, platform: str):
    tools(monkeypatch, platform)

    assert not notifications.supported()
    assert not notifications.notify("Title", "Text")


@pytest.mark.parametrize(
    "ran",
    [
        Ran(returncode=1),
        Ran(error=OSError("gone")),
        Ran(error=subprocess.TimeoutExpired("notify-send", 5)),
    ],
)
def test_a_failing_tool_never_raises(monkeypatch: pytest.MonkeyPatch, ran: Ran):
    tools(monkeypatch, "linux", "notify-send")
    monkeypatch.setattr(notifications.subprocess, "run", ran)

    assert not notifications.notify("Title", "Text")
