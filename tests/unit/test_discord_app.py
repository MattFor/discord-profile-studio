import subprocess
import sys

import pytest

from discord_profile_studio.system import discord_app

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="asks xdg-mime")
handler = discord_app._linux_handler  # pyright: ignore[reportPrivateUsage]


# A browser would show an error page for the link
@linux_only
def test_the_settings_open_only_when_an_app_takes_the_link(monkeypatch: pytest.MonkeyPatch):
    assert not discord_app.open_profile_settings()

    monkeypatch.setattr(discord_app, "_linux_handler", lambda: "discord.desktop")
    assert discord_app.open_profile_settings()


@linux_only
def test_the_handler_comes_from_xdg_mime(monkeypatch: pytest.MonkeyPatch):
    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert command[1:] == ["query", "default", "x-scheme-handler/discord"]
        return subprocess.CompletedProcess(command, 0, "discord.desktop\n", "")

    monkeypatch.setattr(discord_app.shutil, "which", lambda _: "/usr/bin/xdg-mime")
    monkeypatch.setattr(discord_app.subprocess, "run", run)
    assert handler() == "discord.desktop"

    def hangs(command: list[str], **_: object) -> None:
        raise subprocess.TimeoutExpired(command, 5)

    monkeypatch.setattr(discord_app.subprocess, "run", hangs)
    assert handler() == ""

    monkeypatch.setattr(discord_app.shutil, "which", lambda _: None)
    assert handler() == ""
