import plistlib
from pathlib import Path
from typing import override

from discord_profile_studio.system.autostart.base import START_MINIMIZED
from discord_profile_studio.system.autostart.file import FileAutostart
from discord_profile_studio.system.launcher import APP_ID, BUNDLED, window_command
from discord_profile_studio.system.menu_entry.macos import MacMenu


# A launch agent, which launchd reads at the next login
class MacAutostart(FileAutostart):
    def __init__(self, folder: Path | None = None, bundle: MacMenu | None = None) -> None:
        self.folder: Path = folder or Path.home() / "Library/LaunchAgents"
        self.bundle: MacMenu = bundle or MacMenu()

    @override
    def _path(self) -> Path:
        return self.folder / f"{APP_ID}.plist"

    # Through the application when there is one: only then the Dock shows its name and icon.
    # macOS lists the login item by the file name of the first program, so no shell goes between
    @override
    def _render(self, *, minimized: bool) -> bytes:
        launcher = self.bundle.launcher
        command = [str(launcher)] if launcher.is_file() and not BUNDLED else window_command()

        return plistlib.dumps(
            {
                "Label": APP_ID,
                "ProgramArguments": [*command, *([START_MINIMIZED] if minimized else [])],
                "RunAtLoad": True,
                "LimitLoadToSessionType": "Aqua",
                "ProcessType": "Interactive",
            }
        )
