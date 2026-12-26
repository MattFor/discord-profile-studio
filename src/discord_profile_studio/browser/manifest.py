import json
import shutil
import sys
import sysconfig
from pathlib import Path

from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.core.paths import data_dir

# The same names stand in extension/manifest.json and extension/background.js
HOST = "discord_profile_studio"
EXTENSION_ID = "discord-profile-studio@mattfor.com"
SCRIPT = "dps-browser-host"
REGISTRY_KEY = rf"Software\Mozilla\NativeMessagingHosts\{HOST}"


# Firefox and its forks (Waterfox, LibreWolf) read the same place
def manifest_file() -> Path:
    if sys.platform == "win32":
        return data_dir() / f"{HOST}.json"

    if sys.platform == "darwin":
        folder = Path.home() / "Library/Application Support/Mozilla/NativeMessagingHosts"
    else:
        folder = Path.home() / ".mozilla/native-messaging-hosts"

    return folder / f"{HOST}.json"


# The browser needs an absolute path and passes no arguments of ours
def _script() -> str:
    found = shutil.which(SCRIPT, path=sysconfig.get_path("scripts")) or shutil.which(SCRIPT)

    if found is None:
        msg = f"cannot find {SCRIPT}, install Discord Profile Studio again with pip"
        raise ConfigError(msg)

    return str(Path(found).absolute())


def install() -> Path:
    path = manifest_file()
    manifest = {
        "name": HOST,
        "description": "Shows what the browser plays as Discord Rich Presence",
        "path": _script(),
        "type": "stdio",
        "allowed_extensions": [EXTENSION_ID],
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")

    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(path))

    return path


# False when the browser was not set up
def remove() -> bool:
    path = manifest_file()
    found = path.exists()
    path.unlink(missing_ok=True)

    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY)
        except FileNotFoundError:
            return found

        return True

    return found
