from pathlib import Path

from platformdirs import user_data_path

from discord_profile_studio.assets import ICON
from discord_profile_studio.core.paths import write_atomic
from discord_profile_studio.system import desktop_entry
from discord_profile_studio.system.launcher import WINDOW_CLASS
from discord_profile_studio.system.menu_entry.base import MenuEntry

LINES = (
    "Comment=Design Discord Rich Presence and profile widgets",
    "Categories=Utility;",
    "Keywords=discord;presence;rpc;status;widget;",
    # Ties the open window to this entry in docks and task bars
    f"StartupWMClass={WINDOW_CLASS}",
)


class LinuxMenu(MenuEntry):
    def __init__(self, data: Path | None = None) -> None:
        data = data or user_data_path()
        self.entry: Path = data / "applications" / desktop_entry.FILE
        self.icon: Path = data / "icons/hicolor/256x256/apps" / f"{desktop_entry.ICON}.png"

    def install(self) -> Path:
        # By its path: a panel that already runs does not look for new names in the icon theme
        entry = desktop_entry.render(lines=LINES, icon=str(self.icon))

        for path, content in ((self.icon, ICON.read_bytes()), (self.entry, entry)):
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, content)

        return self.entry

    def remove(self) -> bool:
        found = self.entry.exists()
        self.entry.unlink(missing_ok=True)
        self.icon.unlink(missing_ok=True)
        return found
