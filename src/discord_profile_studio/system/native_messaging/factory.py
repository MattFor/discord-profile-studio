import sys
from pathlib import Path

from platformdirs import user_config_path

from discord_profile_studio.core.paths import data_dir
from discord_profile_studio.system.native_messaging.folder import FolderHosts

# The folder where each browser keeps its profiles, Chrome first
LINUX = (
    "google-chrome",
    "chromium",
    "microsoft-edge",
    "BraveSoftware/Brave-Browser",
    "vivaldi",
    "opera",
)
MACOS = (
    "Google/Chrome",
    "Chromium",
    "Microsoft Edge",
    "BraveSoftware/Brave-Browser",
    "Vivaldi",
    "com.operasoftware.Opera",
)


# Waterfox and LibreWolf read the places of Firefox next to their own
def firefox() -> FolderHosts:
    if sys.platform == "win32":
        from discord_profile_studio.system.native_messaging.windows import (  # noqa: PLC0415
            RegistryHosts,
        )

        return RegistryHosts(data_dir())

    if sys.platform == "darwin":
        return FolderHosts(Path.home() / "Library/Application Support/Mozilla/NativeMessagingHosts")

    return FolderHosts(Path.home() / ".mozilla/native-messaging-hosts")


# Chrome and the browsers that are built from Chromium
def chromium() -> list[FolderHosts]:
    if sys.platform == "win32":
        from discord_profile_studio.system.native_messaging.windows import (  # noqa: PLC0415
            CHROME_KEY,
            RegistryHosts,
        )

        # The others look at the key of Chrome after their own
        return [RegistryHosts(data_dir() / "chrome", CHROME_KEY)]

    # user_config_path follows XDG_CONFIG_HOME on macOS too, the browsers there do not
    browsers = (
        [Path.home() / "Library/Application Support" / name for name in MACOS]
        if sys.platform == "darwin"
        else [user_config_path() / name for name in LINUX]
    )
    chrome, *others = browsers

    # Brave and Opera read the folder of Chrome
    return [
        FolderHosts(chrome / "NativeMessagingHosts", *browsers),
        *(FolderHosts(browser / "NativeMessagingHosts", browser) for browser in others),
    ]
