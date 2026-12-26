import sys
from collections.abc import Callable
from typing import LiteralString

from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.system.autostart.base import AutostartBackend


def _windows() -> AutostartBackend:
    from discord_profile_studio.system.autostart.windows import WindowsAutostart  # noqa: PLC0415

    return WindowsAutostart()


def _linux() -> AutostartBackend:
    from discord_profile_studio.system.autostart.linux import LinuxAutostart  # noqa: PLC0415

    return LinuxAutostart()


def _macos() -> AutostartBackend:
    from discord_profile_studio.system.autostart.macos import MacAutostart  # noqa: PLC0415

    return MacAutostart()


PLATFORMS: dict[str, Callable[[], AutostartBackend]] = {
    "win32": _windows,
    "linux": _linux,
    "darwin": _macos,
}


def supported() -> bool:
    return sys.platform in PLATFORMS


def backend() -> AutostartBackend:
    if not supported():
        msg: LiteralString = f"Autostart is not supported on platform {sys.platform}"
        raise AutostartError(msg)

    return PLATFORMS[sys.platform]()
