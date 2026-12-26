import json
import sysconfig
from pathlib import Path

from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.system.native_messaging import backend

# The same names stand in extension/manifest.json and extension/background.js
HOST = "discord_profile_studio"
EXTENSION_ID = "discord-profile-studio@mattfor.com"
SCRIPT = "dps-browser-host"


# Only where pip puts it: a search of PATH takes one from the current folder on Windows
def host_script() -> str:
    name = SCRIPT + (sysconfig.get_config_var("EXE") or "")

    for scheme in (sysconfig.get_default_scheme(), sysconfig.get_preferred_scheme("user")):
        path = Path(sysconfig.get_path("scripts", scheme)) / name

        if path.is_file():
            return str(path.absolute())

    msg = f"cannot find {name} next to Python, install Discord Profile Studio again"
    raise ConfigError(msg)


def install() -> Path:
    manifest = {
        "name": HOST,
        "description": "Shows what the browser plays as Discord Rich Presence",
        "path": host_script(),
        "type": "stdio",
        "allowed_extensions": [EXTENSION_ID],
    }

    return backend().install(HOST, json.dumps(manifest, indent=2) + "\n")


# False when the browser was not set up
def remove() -> bool:
    return backend().remove(HOST)
