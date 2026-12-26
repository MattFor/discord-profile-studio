import sys

from discord_profile_studio.system.menu_entry.base import MenuEntry


def backend() -> MenuEntry:
    if sys.platform == "win32":
        from discord_profile_studio.system.menu_entry.windows import WindowsMenu  # noqa: PLC0415

        return WindowsMenu()

    if sys.platform == "darwin":
        from discord_profile_studio.system.menu_entry.macos import MacMenu  # noqa: PLC0415

        return MacMenu()

    from discord_profile_studio.system.menu_entry.linux import LinuxMenu  # noqa: PLC0415

    return LinuxMenu()
