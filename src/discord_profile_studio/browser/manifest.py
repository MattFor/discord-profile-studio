import json
from pathlib import Path

from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.system.launcher import installed_script
from discord_profile_studio.system.native_messaging import backend

# The same names stand in extension/manifest.json and extension/background.js
HOST = "discord_profile_studio"
EXTENSION_ID = "discord-profile-studio@mattfor.com"
SCRIPT = "dps-browser-host"


def host_script() -> str:
    path = installed_script(SCRIPT)

    if path is None:
        msg = f"cannot find {SCRIPT} next to Python, install Discord Profile Studio again"
        raise ConfigError(msg)

    return str(path)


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
