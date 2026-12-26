from pathlib import Path
from typing import override

from platformdirs import user_config_path

from discord_profile_studio.system import desktop_entry
from discord_profile_studio.system.autostart.base import START_MINIMIZED
from discord_profile_studio.system.autostart.file import FileAutostart


class LinuxAutostart(FileAutostart):
    def __init__(self, autostart_dir: Path | None = None) -> None:
        self.autostart_dir: Path | None = autostart_dir

    @override
    def _path(self) -> Path:
        return (self.autostart_dir or user_config_path() / "autostart") / desktop_entry.FILE

    @override
    def _render(self, *, minimized: bool) -> str:
        return self.render_desktop_entry(minimized=minimized)

    def render_desktop_entry(self, *, minimized: bool) -> str:
        return desktop_entry.render(
            *([START_MINIMIZED] if minimized else []), lines=("X-GNOME-Autostart-enabled=true",)
        )
