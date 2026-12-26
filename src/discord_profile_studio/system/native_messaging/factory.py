import sys
from pathlib import Path

from discord_profile_studio.core.paths import data_dir
from discord_profile_studio.system.native_messaging.folder import FolderHosts


# Waterfox and LibreWolf read the places of Firefox next to their own
def backend() -> FolderHosts:
    if sys.platform == "win32":
        from discord_profile_studio.system.native_messaging.windows import (  # noqa: PLC0415
            RegistryHosts,
        )

        return RegistryHosts(data_dir())

    if sys.platform == "darwin":
        return FolderHosts(Path.home() / "Library/Application Support/Mozilla/NativeMessagingHosts")

    return FolderHosts(Path.home() / ".mozilla/native-messaging-hosts")
