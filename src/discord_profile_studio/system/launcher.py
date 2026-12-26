import sys
import sysconfig
from pathlib import Path

TITLE = "Discord Profile Studio"
# macOS and Windows tell programs apart by such an ID
APP_ID = "com.mattfor.discord-profile-studio"
WINDOW_SCRIPT = "discord-profile-studio-gui"
# As Tk writes it, with a capital
WINDOW_CLASS = "Discord-profile-studio"


# Only where pip puts it: a search of PATH takes one from the current folder on Windows
def installed_script(name: str) -> Path | None:
    name += sysconfig.get_config_var("EXE") or ""

    for scheme in (sysconfig.get_default_scheme(), sysconfig.get_preferred_scheme("user")):
        path = Path(sysconfig.get_path("scripts", scheme)) / name

        if path.is_file():
            return path.absolute()

    return None


# Opens the window, without a console on Windows
def window_command() -> list[str]:
    script = installed_script(WINDOW_SCRIPT)

    if script is not None:
        return [str(script)]

    python = Path(sys.executable)

    if python.name.lower() == "python.exe":
        python = python.with_name("pythonw.exe")

    return [str(python), "-m", "discord_profile_studio", "gui"]
