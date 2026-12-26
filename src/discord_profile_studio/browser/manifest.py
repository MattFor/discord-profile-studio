import json
from pathlib import Path

from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.system.launcher import installed_script
from discord_profile_studio.system.native_messaging import chromium, firefox

# The same names stand in extension/manifest.json and extension/background.js
HOST = "discord_profile_studio"
EXTENSION_ID = "discord-profile-studio@mattfor.com"
# Follows from the key in tools/extension.py
CHROME_EXTENSION_ID = "jfnjfegbmicledmnefgakkmammmnmebd"
SCRIPT = "dps-browser-host"


def host_script() -> str:
    path = installed_script(SCRIPT)

    if path is None:
        msg = f"cannot find {SCRIPT} next to Python, install Discord Profile Studio again"
        raise ConfigError(msg)

    return str(path)


# Firefox refuses a manifest with the field of Chrome, so each kind gets its own
def install() -> list[Path]:
    manifest = {
        "name": HOST,
        "description": "Shows what the browser plays as Discord Rich Presence",
        "path": host_script(),
        "type": "stdio",
    }
    mozilla = manifest | {"allowed_extensions": [EXTENSION_ID]}
    chrome = manifest | {"allowed_origins": [f"chrome-extension://{CHROME_EXTENSION_ID}/"]}

    return [
        firefox().install(HOST, json.dumps(mozilla, indent=2) + "\n"),
        *(
            hosts.install(HOST, json.dumps(chrome, indent=2) + "\n")
            for hosts in chromium()
            if hosts.wanted()
        ),
    ]


# False when no browser was set up
def remove() -> bool:
    removed = [hosts.remove(HOST) for hosts in (firefox(), *chromium())]
    return any(removed)
