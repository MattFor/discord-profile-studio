from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

import pytest

from discord_profile_studio.cli import autostart as login
from discord_profile_studio.core import paths
from discord_profile_studio.core.exceptions import AutostartError, ConfigError
from discord_profile_studio.system.autostart import linux
from discord_profile_studio.system.autostart.base import START_MINIMIZED
from discord_profile_studio.system.autostart.factory import backend, supported
from discord_profile_studio.system.autostart.linux import LinuxAutostart
from discord_profile_studio.system.autostart.macos import MacAutostart
from discord_profile_studio.system.desktop_entry import FILE as DESKTOP_FILE

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from discord_profile_studio.system.autostart.windows import WindowsAutostart

TEST_VALUE_NAME = "DPS-Test-DoNotUse"
USER_ENTRY = b"[Desktop Entry]\r\nExec=/old/dps --edited\r\n# \xff not utf-8\r\n"


def failing_store() -> None:
    msg = "Could not write the settings"
    raise ConfigError(msg)


@pytest.fixture
def linux_backend(tmp_path: Path) -> LinuxAutostart:
    return LinuxAutostart(autostart_dir=tmp_path)


@pytest.fixture
def windows_backend() -> Iterator[WindowsAutostart]:
    from discord_profile_studio.system.autostart.windows import WindowsAutostart  # noqa: PLC0415

    instance = WindowsAutostart(value_name=TEST_VALUE_NAME)
    instance.disable()
    yield instance
    instance.disable()


@pytest.mark.parametrize(
    "key",
    ["[Desktop Entry]", "Type=Application", "Name=", "Exec=", "Terminal=false"],
)
def test_linux_render_contains_required_keys(linux_backend: LinuxAutostart, key: str):
    assert key in linux_backend.render_desktop_entry(minimized=True)


def test_linux_render_ends_with_newline(linux_backend: LinuxAutostart):
    assert linux_backend.render_desktop_entry(minimized=True).endswith("\n")


def test_linux_render_includes_flag_when_minimized(linux_backend: LinuxAutostart):
    assert START_MINIMIZED in linux_backend.render_desktop_entry(minimized=True)


def test_linux_render_omits_flag_when_not_minimized(linux_backend: LinuxAutostart):
    assert START_MINIMIZED not in linux_backend.render_desktop_entry(minimized=False)


def test_linux_render_puts_flag_on_exec_line(linux_backend: LinuxAutostart):
    rendered = linux_backend.render_desktop_entry(minimized=True)
    exec_line = next(line for line in rendered.splitlines() if line.startswith("Exec="))
    assert START_MINIMIZED in exec_line


def test_linux_render_disables_terminal(linux_backend: LinuxAutostart):
    assert "Terminal=false" in linux_backend.render_desktop_entry(minimized=True)


def test_linux_enabled_is_false_without_entry(linux_backend: LinuxAutostart):
    assert not linux_backend.enabled()


def test_linux_enable_creates_desktop_file(linux_backend: LinuxAutostart, tmp_path: Path):
    linux_backend.enable(minimized=True)
    assert (tmp_path / DESKTOP_FILE).exists()


def test_linux_enable_sets_enabled(linux_backend: LinuxAutostart):
    linux_backend.enable(minimized=True)
    assert linux_backend.enabled()


def test_linux_enable_writes_rendered_entry(linux_backend: LinuxAutostart, tmp_path: Path):
    linux_backend.enable(minimized=True)
    written = (tmp_path / DESKTOP_FILE).read_text(encoding="utf-8")
    assert written == linux_backend.render_desktop_entry(minimized=True)


def test_linux_enable_twice_keeps_single_file(linux_backend: LinuxAutostart, tmp_path: Path):
    linux_backend.enable(minimized=True)
    linux_backend.enable(minimized=True)
    assert len(list(tmp_path.iterdir())) == 1


def test_linux_enable_creates_missing_directory(tmp_path: Path):
    directory = tmp_path / "missing" / "autostart"
    LinuxAutostart(autostart_dir=directory).enable(minimized=True)
    assert (directory / DESKTOP_FILE).exists()


def test_linux_enable_keeps_the_old_entry_when_the_write_fails(
    linux_backend: LinuxAutostart, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def full_disk(_descriptor: int) -> None:
        msg = "No space left on device"
        raise OSError(msg)

    (tmp_path / DESKTOP_FILE).write_bytes(USER_ENTRY)
    monkeypatch.setattr(paths.os, "fsync", full_disk)

    with pytest.raises(AutostartError, match="No space left"):
        linux_backend.enable(minimized=True)

    assert [path.read_bytes() for path in tmp_path.iterdir()] == [USER_ENTRY]


def test_linux_disable_removes_desktop_file(linux_backend: LinuxAutostart, tmp_path: Path):
    linux_backend.enable(minimized=True)
    linux_backend.disable()
    assert not (tmp_path / DESKTOP_FILE).exists()


def test_linux_disable_without_entry_is_silent(linux_backend: LinuxAutostart):
    linux_backend.disable()
    assert not linux_backend.enabled()


def test_linux_disable_twice_is_silent(linux_backend: LinuxAutostart):
    linux_backend.enable(minimized=True)
    linux_backend.disable()
    linux_backend.disable()
    assert not linux_backend.enabled()


def test_linux_disable_reports_an_entry_that_cannot_be_removed(
    linux_backend: LinuxAutostart, tmp_path: Path
):
    (tmp_path / DESKTOP_FILE).mkdir()

    with pytest.raises(AutostartError, match="Failed to disable autostart"):
        linux_backend.disable()


def test_linux_default_directory_is_autostart_under_user_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(linux, "user_config_path", lambda: tmp_path)
    LinuxAutostart().enable(minimized=True)
    assert (tmp_path / "autostart" / DESKTOP_FILE).exists()


def test_linux_snapshot_puts_back_the_exact_entry(linux_backend: LinuxAutostart, tmp_path: Path):
    (tmp_path / DESKTOP_FILE).write_bytes(USER_ENTRY)
    restore = linux_backend.snapshot()

    linux_backend.disable()
    restore()

    assert (tmp_path / DESKTOP_FILE).read_bytes() == USER_ENTRY


def test_linux_snapshot_without_an_entry_removes_one_added_later(linux_backend: LinuxAutostart):
    restore = linux_backend.snapshot()

    linux_backend.enable(minimized=True)
    restore()

    assert not linux_backend.enabled()


def test_linux_snapshot_reports_an_unreadable_entry(linux_backend: LinuxAutostart, tmp_path: Path):
    (tmp_path / DESKTOP_FILE).mkdir()

    with pytest.raises(AutostartError, match="Failed to read autostart state"):
        linux_backend.snapshot()


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a file that its owner cannot read",
)
def test_apply_off_removes_an_entry_that_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(login, "backend", lambda: LinuxAutostart(autostart_dir=tmp_path))
    entry = tmp_path / DESKTOP_FILE
    entry.write_bytes(USER_ENTRY)
    entry.chmod(0)
    stored: list[bool] = []

    login.apply(enabled=False, store=lambda: stored.append(True))

    assert stored == [True]
    assert not entry.exists()


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a file that its owner cannot read",
)
def test_apply_off_says_that_an_unreadable_entry_is_gone_when_the_setting_cannot_be_stored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(login, "backend", lambda: LinuxAutostart(autostart_dir=tmp_path))
    entry = tmp_path / DESKTOP_FILE
    entry.write_bytes(USER_ENTRY)
    entry.chmod(0)

    with pytest.raises(AutostartError, match=r"Could not write the settings; .* already removed"):
        login.apply(False, failing_store)  # noqa: FBT003

    assert not entry.exists()


@pytest.mark.parametrize("enabled", [True, False])
def test_apply_puts_back_a_user_entry_when_the_setting_cannot_be_stored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, enabled: bool
):
    monkeypatch.setattr(login, "backend", lambda: LinuxAutostart(autostart_dir=tmp_path))
    (tmp_path / DESKTOP_FILE).write_bytes(USER_ENTRY)

    with pytest.raises(ConfigError):
        login.apply(enabled, failing_store)

    assert (tmp_path / DESKTOP_FILE).read_bytes() == USER_ENTRY


def test_apply_puts_back_a_user_entry_when_the_login_entry_cannot_be_changed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    class Truncating(LinuxAutostart):
        def enable(self, *, minimized: bool = True) -> None:
            assert minimized
            (tmp_path / DESKTOP_FILE).write_bytes(b"[Desk")
            msg = "Failed to enable autostart: disk full"
            raise AutostartError(msg)

    monkeypatch.setattr(login, "backend", lambda: Truncating(autostart_dir=tmp_path))
    (tmp_path / DESKTOP_FILE).write_bytes(USER_ENTRY)

    with pytest.raises(AutostartError, match="disk full"):
        login.apply(True, lambda: None)  # noqa: FBT003

    assert (tmp_path / DESKTOP_FILE).read_bytes() == USER_ENTRY


def test_apply_reports_a_failed_restore_with_the_error_before_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(login, "backend", lambda: LinuxAutostart(autostart_dir=tmp_path))
    (tmp_path / DESKTOP_FILE).write_bytes(USER_ENTRY)

    def store() -> None:
        (tmp_path / DESKTOP_FILE).mkdir()
        failing_store()

    with pytest.raises(
        AutostartError, match="Could not write the settings; Failed to restore autostart"
    ):
        login.apply(False, store)  # noqa: FBT003


def test_apply_removes_a_new_entry_when_the_setting_cannot_be_stored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(login, "backend", lambda: LinuxAutostart(autostart_dir=tmp_path))

    with pytest.raises(ConfigError):
        login.apply(True, failing_store)  # noqa: FBT003

    assert not (tmp_path / DESKTOP_FILE).exists()


def test_backend_returns_linux_on_linux(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert isinstance(backend(), LinuxAutostart)


def test_backend_returns_macos_on_darwin(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(backend(), MacAutostart)


@pytest.mark.parametrize("platform", ["freebsd", "cygwin"])
def test_backend_rejects_unsupported_platform(monkeypatch: pytest.MonkeyPatch, platform: str):
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(AutostartError):
        backend()


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("linux", True), ("win32", True), ("darwin", True), ("freebsd", False)],
)
def test_supported_names_the_platforms_with_a_backend(
    monkeypatch: pytest.MonkeyPatch, platform: str, *, expected: bool
):
    monkeypatch.setattr(sys, "platform", platform)
    assert supported() is expected


@pytest.mark.windows
def test_backend_returns_windows_on_win32(monkeypatch: pytest.MonkeyPatch):
    from discord_profile_studio.system.autostart.windows import WindowsAutostart  # noqa: PLC0415

    monkeypatch.setattr(sys, "platform", "win32")
    assert isinstance(backend(), WindowsAutostart)


@pytest.mark.windows
def test_windows_enabled_is_false_without_value(windows_backend: WindowsAutostart):
    assert not windows_backend.enabled()


@pytest.mark.windows
def test_windows_enable_sets_enabled(windows_backend: WindowsAutostart):
    windows_backend.enable(minimized=True)
    assert windows_backend.enabled()


@pytest.mark.windows
def test_windows_disable_clears_enabled(windows_backend: WindowsAutostart):
    windows_backend.enable(minimized=True)
    windows_backend.disable()
    assert not windows_backend.enabled()


@pytest.mark.windows
def test_windows_disable_without_value_is_silent(windows_backend: WindowsAutostart):
    windows_backend.disable()
    assert not windows_backend.enabled()


@pytest.mark.windows
def test_windows_snapshot_puts_back_the_exact_value_and_type(windows_backend: WindowsAutostart):
    import winreg  # noqa: PLC0415

    from discord_profile_studio.system.autostart.windows import RUN_KEY  # noqa: PLC0415

    edited = r'"%LOCALAPPDATA%\old dps\pythonw.exe" -m discord_profile_studio gui'
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, TEST_VALUE_NAME, 0, winreg.REG_EXPAND_SZ, edited)
    restore = windows_backend.snapshot()

    windows_backend.disable()
    restore()

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
        assert winreg.QueryValueEx(key, TEST_VALUE_NAME) == (edited, winreg.REG_EXPAND_SZ)


@pytest.mark.windows
def test_windows_snapshot_names_the_os_error(
    windows_backend: WindowsAutostart, monkeypatch: pytest.MonkeyPatch
):
    import winreg  # noqa: PLC0415

    def denied(**_: object) -> None:
        msg = "Access is denied"
        raise PermissionError(msg)

    with monkeypatch.context() as patched:
        patched.setattr(winreg, "OpenKey", denied)

        with pytest.raises(AutostartError, match="Access is denied"):
            windows_backend.snapshot()


@pytest.mark.windows
def test_windows_snapshot_without_a_value_removes_one_added_later(
    windows_backend: WindowsAutostart,
):
    restore = windows_backend.snapshot()

    windows_backend.enable(minimized=True)
    restore()

    assert not windows_backend.enabled()


@pytest.mark.windows
def test_windows_enable_writes_flag(windows_backend: WindowsAutostart):
    import winreg  # noqa: PLC0415

    from discord_profile_studio.system.autostart.windows import RUN_KEY  # noqa: PLC0415

    windows_backend.enable(minimized=True)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
        value, _ = winreg.QueryValueEx(key, TEST_VALUE_NAME)
    assert START_MINIMIZED in value
