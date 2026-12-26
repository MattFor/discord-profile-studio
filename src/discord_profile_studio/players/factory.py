import sys

from discord_profile_studio.core.exceptions import PlayerError
from discord_profile_studio.players.base import Players


def connect() -> Players:
    if sys.platform == "linux":
        from discord_profile_studio.players.linux import LinuxPlayers  # noqa: PLC0415

        return LinuxPlayers()

    if sys.platform == "win32":
        from discord_profile_studio.players.windows import WindowsPlayers  # noqa: PLC0415

        return WindowsPlayers()

    if sys.platform == "darwin":
        from discord_profile_studio.players.macos import MacPlayers  # noqa: PLC0415

        return MacPlayers()

    msg = f"desktop players are not supported on {sys.platform}"
    raise PlayerError(msg)
