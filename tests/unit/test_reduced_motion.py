import subprocess
from typing import Any

import pytest

from discord_profile_studio.system import reduced_motion


@pytest.mark.parametrize(
    ("platform", "answer", "expected"),
    [
        ("linux", "false\n", True),
        ("linux", "true\n", False),
        ("linux", None, False),
        ("darwin", "1\n", True),
        ("darwin", "0\n", False),
        # Never set
        ("darwin", "", False),
    ],
)
def test_the_setting_of_the_system_is_read(
    monkeypatch: pytest.MonkeyPatch, platform: str, answer: str | None, expected: object
):
    def run(command: tuple[str, ...], **_: Any) -> subprocess.CompletedProcess[str]:
        if answer is None:
            raise FileNotFoundError(command[0])

        return subprocess.CompletedProcess(command, 0, answer)

    monkeypatch.setattr(reduced_motion.sys, "platform", platform)
    monkeypatch.setattr(subprocess, "run", run)

    assert reduced_motion.reduced() is expected


@pytest.mark.windows
def test_windows_answers():
    assert reduced_motion.reduced() in {True, False}
