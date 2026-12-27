import plistlib
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tkinter as tk
from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import menu
from discord_profile_studio.system import launcher
from discord_profile_studio.system.autostart.macos import MacAutostart
from discord_profile_studio.system.menu_entry import MenuEntry, macos
from discord_profile_studio.system.menu_entry.linux import LinuxMenu
from discord_profile_studio.system.menu_entry.macos import PYTHON, MacMenu

SCRIPT = Path("/opt/my apps/żółw/discord-profile-studio-gui")


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "installed_script", lambda _: SCRIPT)


def lines(entry: Path) -> dict[str, str]:
    pairs = [line.split("=", 1) for line in entry.read_text("utf-8").splitlines() if "=" in line]
    return {key: value for key, value in pairs}  # noqa: C416


@pytest.mark.usefixtures("script")
@pytest.mark.posix
def test_linux_entry_opens_the_window_and_names_its_icon(tmp_path: Path):
    entry = LinuxMenu(tmp_path).install()

    written = lines(entry)
    assert entry.parent == tmp_path / "applications"
    assert written["Name"] == "Discord Profile Studio"
    assert written["Exec"] == f'"{SCRIPT}"'
    # A path and not a name, which a running panel would look up in an old list of icons
    assert Path(written["Icon"]).is_absolute()
    assert Image.open(written["Icon"]).size == (256, 256)


# The fixture skips the test where there is no display
@pytest.mark.gui
@pytest.mark.usefixtures("root")
def test_linux_entry_names_the_class_of_the_window(tmp_path: Path):
    window = tk.Tk(className=launcher.WINDOW_CLASS)
    shown = window.winfo_class()
    window.destroy()

    assert lines(LinuxMenu(tmp_path).install())["StartupWMClass"] == shown


@pytest.mark.skipif(shutil.which("desktop-file-validate") is None, reason="needs the validator")
@pytest.mark.usefixtures("script")
def test_linux_entry_is_valid(tmp_path: Path):
    entry = LinuxMenu(tmp_path).install()
    checked = subprocess.run(  # noqa: S603
        ["desktop-file-validate", entry],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )

    assert (checked.returncode, checked.stdout) == (0, "")


def test_linux_remove_takes_the_icon_too(tmp_path: Path):
    entry = LinuxMenu(tmp_path)
    entry.install()

    assert entry.remove()
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
    assert not entry.remove()


@pytest.mark.posix
def test_macos_bundle_starts_the_python_of_this_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(sys, "executable", "/opt/it's mine/bin/python")
    bundle = MacMenu(tmp_path / "my apps")
    bundle.install()

    info = plistlib.loads(bundle.info.read_bytes())
    assert info["CFBundleName"] == "Discord Profile Studio"
    assert info["NSAppleEventsUsageDescription"]
    assert bundle.launcher.name == info["CFBundleExecutable"]
    assert Image.open(bundle.bundle / "Contents/Resources/icon.icns").size == (1024, 1024)

    python = bundle.launcher.with_name(PYTHON)
    assert python.resolve().is_file()
    python.unlink()
    python.write_text('#!/bin/sh\necho "$PYTHONEXECUTABLE" "$@"\n')
    python.chmod(0o755)

    shown = subprocess.check_output([bundle.launcher, "--minimized"], text=True)  # noqa: S603
    assert shown == "/opt/it's mine/bin/python -P -m discord_profile_studio gui --minimized\n"


@pytest.mark.posix
def test_macos_bundle_survives_an_update_that_breaks_its_python(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    mine = tmp_path / "python"
    mine.write_text('#!/bin/sh\necho "$@"\n')
    mine.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(mine))
    bundle = MacMenu(tmp_path)
    bundle.install()
    python = bundle.launcher.with_name(PYTHON)
    python.unlink()
    python.write_text("#!/bin/sh\nexit 1\n")
    python.chmod(0o755)

    shown = subprocess.check_output([bundle.launcher], text=True)  # noqa: S603

    assert shown == "-P -m discord_profile_studio gui\n"


@pytest.mark.macos
def test_macos_bundle_is_signed_with_the_id_of_the_studio(tmp_path: Path):
    bundle = MacMenu(tmp_path)
    bundle.install()
    python = bundle.launcher.with_name(PYTHON)

    if python.is_symlink():
        pytest.skip("a copy of this Python does not run")

    for signed in (python, bundle.bundle):
        subprocess.run(["codesign", "--verify", "--strict", signed], check=True)  # noqa: S603, S607
        shown = subprocess.run(  # noqa: S603
            ["codesign", "--display", "--verbose", signed],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        )
        assert f"Identifier={launcher.APP_ID}\n" in shown.stderr


@pytest.mark.posix
def test_macos_bundle_links_to_a_python_that_cannot_be_copied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    def refuse(*_: object, **__: object) -> None:
        raise subprocess.CalledProcessError(1, "python")

    monkeypatch.setattr(macos.subprocess, "run", refuse)
    bundle = MacMenu(tmp_path)
    bundle.install()

    assert bundle.launcher.with_name(PYTHON).is_symlink()


@pytest.mark.posix
def test_macos_bundle_is_replaced_and_removed(tmp_path: Path):
    bundle = MacMenu(tmp_path)

    assert bundle.install() == bundle.install()
    assert bundle.remove()
    assert not bundle.bundle.exists()
    assert not bundle.remove()


@pytest.mark.posix
def test_macos_leaves_another_program_of_that_name_alone(tmp_path: Path):
    bundle = MacMenu(tmp_path)
    bundle.info.parent.mkdir(parents=True)
    bundle.info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.other"}))

    with pytest.raises(FileExistsError):
        bundle.install()

    assert not bundle.remove()
    assert bundle.info.exists()


@pytest.mark.posix
@pytest.mark.usefixtures("script")
def test_macos_login_starts_the_bundle_while_there_is_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    bundle = MacMenu(tmp_path)
    login = MacAutostart(tmp_path / "agents", bundle)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(menu, "backend", lambda: bundle)
    monkeypatch.setattr(menu.login, "backend", lambda: login)

    def started(*command: str) -> list[str]:
        assert CliRunner().invoke(app, ["menu", *command]).exit_code == 0
        (entry,) = (tmp_path / "agents").iterdir()
        agent = plistlib.loads(entry.read_bytes())
        assert agent["RunAtLoad"]
        return agent["ProgramArguments"]

    login.enable()

    assert started("install") == [str(bundle.launcher), "--minimized"]
    assert started("remove") == [str(SCRIPT), "--minimized"]


@pytest.mark.posix
def test_macos_menu_leaves_a_login_start_off(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    login = MacAutostart(tmp_path / "agents", MacMenu(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(menu, "backend", lambda: MacMenu(tmp_path))
    monkeypatch.setattr(menu.login, "backend", lambda: login)

    assert CliRunner().invoke(app, ["menu", "install"]).exit_code == 0
    assert not login.enabled()


@pytest.mark.windows
@pytest.mark.usefixtures("script")
def test_windows_shortcut_keeps_every_letter_of_its_paths(tmp_path: Path):
    from discord_profile_studio.system.menu_entry.windows import WindowsMenu  # noqa: PLC0415

    entry = WindowsMenu(tmp_path / "menü 日本", tmp_path / "żółw")
    shortcut = entry.install().read_bytes()

    for text in (SCRIPT.name, str(entry.icon), launcher.APP_ID):
        assert text.encode("utf-16-le") in shortcut

    assert entry.icon.exists()
    assert entry.remove()
    assert not entry.remove()


@pytest.mark.windows
def test_windows_finds_the_start_menu():
    from discord_profile_studio.system.menu_entry.windows import WindowsMenu  # noqa: PLC0415

    assert WindowsMenu().shortcut.parent.is_dir()


class FakeEntry(MenuEntry):
    def __init__(self) -> None:
        self.there: bool = False

    def install(self) -> Path:
        self.there = True
        return SCRIPT

    def remove(self) -> bool:
        there, self.there = self.there, False
        return there


def test_command_installs_and_removes(monkeypatch: pytest.MonkeyPatch):
    entry = FakeEntry()
    monkeypatch.setattr(menu, "backend", lambda: entry)
    runner = CliRunner()

    assert str(SCRIPT) in runner.invoke(app, ["menu", "install"]).output
    assert entry.there
    assert "no longer" in runner.invoke(app, ["menu", "remove"]).output
    assert "was not in" in runner.invoke(app, ["menu", "remove"]).output


@pytest.mark.parametrize("command", ["install", "remove"])
def test_command_reports_a_failure(monkeypatch: pytest.MonkeyPatch, command: str):
    def full(_: MenuEntry) -> Path:
        msg = "No space left on device"
        raise OSError(msg)

    monkeypatch.setattr(FakeEntry, command, full)
    monkeypatch.setattr(menu, "backend", FakeEntry)

    result = CliRunner().invoke(app, ["menu", command])

    assert result.exit_code == 1
    assert "application menu: No space left" in result.stderr


def test_window_command_without_a_script_runs_the_package(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(launcher, "installed_script", lambda _: None)

    command = launcher.window_command()

    assert shlex.join(command[1:]) == "-m discord_profile_studio gui"
    assert Path(command[0]).parent == Path(sys.executable).parent


def test_window_command_takes_the_python_without_a_console(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(launcher, "installed_script", lambda _: None)
    monkeypatch.setattr(sys, "executable", "/venv/Scripts/Python.exe")

    assert Path(launcher.window_command()[0]) == Path("/venv/Scripts/pythonw.exe")


def test_a_build_with_its_own_python_finds_the_programs_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    exe = sysconfig.get_config_var("EXE") or ""
    window, dps = tmp_path / f"{launcher.TITLE}{exe}", tmp_path / f"dps{exe}"
    monkeypatch.setattr(launcher, "BUNDLED", True)
    monkeypatch.setattr(launcher, "WINDOW_SCRIPT", launcher.TITLE)
    monkeypatch.setattr(sys, "executable", str(window))

    for program in (window, dps):
        program.touch()

    assert launcher.window_command() == [str(window)]
    assert launcher.program_command() == [str(dps)]


@pytest.fixture
def appimage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(launcher, "BUNDLED", True)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "mount/usr/lib/dps"))
    monkeypatch.setenv("APPDIR", str(tmp_path / "mount"))
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Studio.AppImage"))
    return str(tmp_path / "Studio.AppImage")


# The folder with the programs is gone when the window closes
def test_an_appimage_starts_its_file_and_not_the_programs_in_it(appimage: str):
    assert launcher.program_command() == [appimage]
    assert launcher.window_command() == [appimage, "gui"]


def test_the_variables_of_another_appimage_change_nothing(
    appimage: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_terminal")  # noqa: S108

    assert launcher.appimage() is None
    assert appimage not in launcher.window_command()


def test_a_macos_application_adds_no_second_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(macos, "BUNDLED", True)

    with pytest.raises(FileExistsError, match="already"):
        MacMenu(tmp_path).install()

    assert not list(tmp_path.iterdir())
