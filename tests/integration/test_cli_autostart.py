import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import config as config_cli, gui as gui_cli
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.gui import app as gui_app
from discord_profile_studio.system.autostart import linux
from discord_profile_studio.system.autostart.base import MODULE_COMMAND
from discord_profile_studio.system.autostart.linux import LinuxAutostart
from tests.conftest import FakeAutostart

runner = CliRunner()

GUI_SCRIPT = "/opt/dps/bin/discord-profile-studio-gui"


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "settings_file", lambda: path)
    monkeypatch.setattr(config_cli, "settings_file", lambda: path)
    return path


@pytest.fixture
def launches(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(gui_cli, "_launch", lambda **options: calls.append(options))
    return calls


def dps(*args: str) -> Result:
    return runner.invoke(app, list(args))


def stored(settings: Path) -> bool:
    return json.loads(settings.read_text())["autostart"]


def exec_line(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, script: str | None) -> str:
    monkeypatch.setattr(linux.shutil, "which", lambda _: script)
    entry = LinuxAutostart(autostart_dir=tmp_path).render_desktop_entry(minimized=True)
    return next(line for line in entry.splitlines() if line.startswith("Exec="))


def test_enable_adds_the_login_entry_and_stores_the_setting(
    settings: Path, login_entry: FakeAutostart
):
    result = dps("tray", "autostart", "--enable")

    assert result.exit_code == 0, result.output
    assert "Autostart enabled" in result.output
    assert login_entry.active
    assert login_entry.minimized is True
    assert stored(settings) is True


def test_disable_removes_the_login_entry_and_stores_the_setting(
    settings: Path, login_entry: FakeAutostart
):
    login_entry.active = True
    config.save(config.Settings(autostart=True))

    result = dps("tray", "autostart", "--disable")

    assert result.exit_code == 0, result.output
    assert "Autostart disabled" in result.output
    assert not login_entry.active
    assert stored(settings) is False


@pytest.mark.parametrize(("active", "word"), [(True, "enabled"), (False, "disabled")])
def test_autostart_without_a_flag_prints_the_login_entry_state(
    login_entry: FakeAutostart, *, active: bool, word: str
):
    login_entry.active = active
    config.save(config.Settings(autostart=active))

    result = dps("tray", "autostart")

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == word
    assert "warning" not in result.output


def test_autostart_without_a_flag_warns_when_the_setting_disagrees():
    config.save(config.Settings(autostart=True))

    result = dps("tray", "autostart")

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "disabled"
    assert "stored autostart setting is true" in result.stderr


def test_autostart_without_a_flag_leaves_the_settings_file_alone(settings: Path):
    assert dps("tray", "autostart").exit_code == 0
    assert not settings.exists()


def test_failed_login_entry_leaves_the_setting_unchanged(
    settings: Path, login_entry: FakeAutostart
):
    login_entry.error = AutostartError("Failed to enable autostart: denied")

    result = dps("tray", "autostart", "--enable")

    assert result.exit_code == 1
    assert "denied" in result.output
    assert not settings.exists()


def test_unsupported_platform_fails_cleanly(monkeypatch: pytest.MonkeyPatch, settings: Path):
    monkeypatch.undo()
    monkeypatch.setattr(config, "settings_file", lambda: settings)
    monkeypatch.setattr(sys, "platform", "sunos5")

    result = dps("tray", "autostart", "--enable")

    assert result.exit_code == 1
    assert "not supported on platform sunos5" in result.output
    assert not settings.exists()


@pytest.mark.parametrize(("value", "active"), [("on", True), ("false", False)])
def test_config_set_autostart_applies_the_login_entry(
    settings: Path, login_entry: FakeAutostart, value: str, *, active: bool
):
    login_entry.active = not active

    result = dps("config", "set", "autostart", value)

    assert result.exit_code == 0, result.output
    assert login_entry.active is active
    assert stored(settings) is active


def test_config_set_autostart_keeps_the_setting_when_the_login_entry_fails(
    settings: Path, login_entry: FakeAutostart
):
    login_entry.error = AutostartError("Failed to enable autostart: denied")

    result = dps("config", "set", "autostart", "true")

    assert result.exit_code == 1
    assert "denied" in result.output
    assert not settings.exists()


def test_config_set_other_keys_leaves_the_login_entry_alone(login_entry: FakeAutostart):
    login_entry.error = AutostartError("must not be touched")

    assert dps("config", "set", "theme", "light").exit_code == 0


def test_registered_gui_script_opens_the_studio_minimised(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, launches: list[dict[str, object]]
):
    command = exec_line(monkeypatch, tmp_path, GUI_SCRIPT).removeprefix("Exec=")
    monkeypatch.setattr(sys, "argv", command.split())

    with pytest.raises(SystemExit) as exit_info:
        gui_app.run()

    assert exit_info.value.code == 0
    assert launches == [{"favourite": None, "minimized": True, "tray": True}]


def test_registered_module_fallback_opens_the_studio_minimised(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, launches: list[dict[str, object]]
):
    command = exec_line(monkeypatch, tmp_path, None).removeprefix(f"Exec={sys.executable} -m ")
    assert command.startswith(MODULE_COMMAND.removeprefix("-m "))

    result = dps(*command.split()[1:])

    assert result.exit_code == 0, result.output
    assert launches == [{"favourite": None, "minimized": True, "tray": True}]


@pytest.mark.windows
@pytest.mark.parametrize("script", [r"C:\dps\Scripts\discord-profile-studio-gui.exe", None])
def test_windows_run_key_command_opens_the_studio_minimised(
    monkeypatch: pytest.MonkeyPatch, launches: list[dict[str, object]], script: str | None
):
    from discord_profile_studio.system.autostart import windows  # noqa: PLC0415

    monkeypatch.setattr(windows.shutil, "which", lambda _: script)
    command = windows.WindowsAutostart().command(minimized=True)
    arguments = command.split('" ', 1)[1].split()

    if script is None:
        assert arguments[:2] == ["-m", "discord_profile_studio"]
        result = dps(*arguments[2:])
    else:
        result = runner.invoke(gui_cli.app, arguments)

    assert result.exit_code == 0, result.output
    assert launches == [{"favourite": None, "minimized": True, "tray": True}]
