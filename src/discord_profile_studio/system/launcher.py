import os
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Any

TITLE = "Discord Profile Studio"
# macOS and Windows tell programs apart by such an ID
APP_ID = "com.mattfor.discord-profile-studio"
# A build that brings its own Python, where the programs are beside each other
BUNDLED = bool(getattr(sys, "frozen", False))
WINDOW_SCRIPT = TITLE if BUNDLED else "discord-profile-studio-gui"
# As Tk writes it, with a capital
WINDOW_CLASS = "Discord-profile-studio"


# The one file of an AppImage. The programs in it are in a folder that is gone when it ends. The
# folder is compared because a terminal that is an AppImage hands its own variables on
def appimage() -> str | None:
    folder = os.environ.get("APPDIR")
    inside = BUNDLED and folder and Path(sys.executable).is_relative_to(folder)
    return os.environ.get("APPIMAGE") if inside else None


# Only where pip puts it: a search of PATH takes one from the current folder on Windows
def installed_script(name: str) -> Path | None:
    name += sysconfig.get_config_var("EXE") or ""
    schemes = (sysconfig.get_default_scheme(), sysconfig.get_preferred_scheme("user"))
    folders = (
        [Path(sys.executable).parent]
        if BUNDLED
        else [Path(sysconfig.get_path("scripts", scheme)) for scheme in schemes]
    )

    for folder in folders:
        if (folder / name).is_file():
            return (folder / name).absolute()

    return None


# dps itself, for a part that runs in a process of its own
def program_command() -> list[str]:
    if image := appimage():
        return [image]

    script = installed_script("dps") if BUNDLED else None
    return [str(script)] if script else [sys.executable, "-m", "discord_profile_studio"]


# Opens the window, without a console on Windows
def window_command() -> list[str]:
    if image := appimage():
        return [image, "gui"]

    script = installed_script(WINDOW_SCRIPT)

    if script is not None:
        return [str(script)]

    python = Path(sys.executable)

    if python.name.lower() == "python.exe":
        python = python.with_name("pythonw.exe")

    return [str(python), "-m", "discord_profile_studio", "gui"]


# A program that outlives this one
def start(command: list[str]) -> subprocess.Popen[Any]:
    quiet = subprocess.DEVNULL
    # A detached venv launcher would give the real interpreter a visible console
    detach: dict[str, Any] = (
        {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )

    return subprocess.Popen(command, stdin=quiet, stdout=quiet, stderr=quiet, **detach)  # noqa: S603
