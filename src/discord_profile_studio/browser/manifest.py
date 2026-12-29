import json
from pathlib import Path

from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.core.paths import data_dir
from discord_profile_studio.system.launcher import appimage, installed_script
from discord_profile_studio.system.native_messaging import chromium, firefox

# The browser extension has the same names. Its repository is discord-profile-studio-addons, and its
# tests compare them
HOST = "discord_profile_studio"
EXTENSION_ID = "discord-profile-studio@mattfor.com"
# Follows from the key in chrome.json there
CHROME_EXTENSION_ID = "jfnjfegbmicledmnefgakkmammmnmebd"
SCRIPT = "dps-browser-host"


# A browser starts a path without words after it, so an AppImage gets the name of the script
def _link() -> Path:
    return data_dir() / SCRIPT


def host_script() -> str:
    if image := appimage():
        _link().parent.mkdir(parents=True, exist_ok=True)
        _link().unlink(missing_ok=True)
        _link().symlink_to(image)
        return str(_link())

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
    _link().unlink(missing_ok=True)
    removed = [hosts.remove(HOST) for hosts in (firefox(), *chromium())]
    return any(removed)
