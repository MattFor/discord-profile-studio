import subprocess
from typing import Any

import pytest

from discord_profile_studio.system import monitors

TWO_MONITORS = (
    "Monitors: 2\n"
    " 0: +*DP-1 1920/527x1080/296+0+0  DP-1\n"
    " 1: +HDMI-1 2560/597x1440/336-2560-360  HDMI-1\n"
)


def xrandr(
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    returncode: int = 0,
    error: Exception | None = None,
) -> None:
    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        if error is not None:
            raise error

        return subprocess.CompletedProcess(command, returncode, TWO_MONITORS, "")

    monkeypatch.setattr(monitors.sys, "platform", platform)
    monkeypatch.setattr(monitors.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(monitors.subprocess, "run", run)


def test_linux_reads_positive_and_negative_offsets_from_xrandr(monkeypatch: pytest.MonkeyPatch):
    xrandr(monkeypatch, "linux")

    assert monitors.connected() == [(0, 0, 1920, 1080), (-2560, -360, 0, 1080)]


def test_linux_without_xrandr_knows_no_monitors(monkeypatch: pytest.MonkeyPatch):
    xrandr(monkeypatch, "linux")
    monkeypatch.setattr(monitors.shutil, "which", lambda _: None)

    assert monitors.connected() == []


@pytest.mark.parametrize(
    ("returncode", "error"),
    [(1, None), (0, OSError("gone")), (0, subprocess.TimeoutExpired("xrandr", 2))],
)
def test_a_failing_xrandr_means_no_known_monitors(
    monkeypatch: pytest.MonkeyPatch, returncode: int, error: Exception | None
):
    xrandr(monkeypatch, "linux", returncode, error)

    assert monitors.connected() == []


@pytest.mark.parametrize("platform", ["darwin", "freebsd14"])
def test_an_unsupported_platform_knows_no_monitors(monkeypatch: pytest.MonkeyPatch, platform: str):
    xrandr(monkeypatch, platform)

    assert monitors.connected() == []


@pytest.mark.windows
def test_windows_returns_the_connected_monitors():
    rects = monitors.connected()

    assert rects
    assert all(right > left and bottom > top for left, top, right, bottom in rects)
