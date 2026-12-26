import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from platformdirs import user_config_path

from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.core.paths import write_atomic
from discord_profile_studio.system.autostart.base import (
    APP_NAME,
    MODULE_COMMAND,
    START_MINIMIZED,
    AutostartBackend,
)

DESKTOP_FILE = "discord-profile-studio.desktop"
EXEC_ESCAPED = ("\\", '"', "`", "$")


# Desktop Entry spec: a quoted Exec argument escapes these with a backslash, and % doubles
def quote_exec(argument: str) -> str:
    for char in EXEC_ESCAPED:
        argument = argument.replace(char, "\\" + char)
    return '"' + argument.replace("%", "%%") + '"'


class LinuxAutostart(AutostartBackend):
    def __init__(self, autostart_dir: Path | None = None) -> None:
        self.autostart_dir: Path | None = autostart_dir

    def _dir(self) -> Path:
        if self.autostart_dir is not None:
            return self.autostart_dir
        return user_config_path() / "autostart"

    def _path(self) -> Path:
        return self._dir() / DESKTOP_FILE

    def _exec(self, *, minimized: bool) -> str:
        script = shutil.which("discord-profile-studio-gui")
        exe = quote_exec(script or sys.executable)
        if script is None:
            exe = f"{exe} {MODULE_COMMAND}"
        if minimized:
            exe = exe + " " + START_MINIMIZED
        return exe.replace("\\", "\\\\")

    def enabled(self) -> bool:
        return self._path().exists()

    def enable(self, *, minimized: bool = True) -> None:
        try:
            self._dir().mkdir(parents=True, exist_ok=True)
            write_atomic(self._path(), self.render_desktop_entry(minimized=minimized))
        except OSError as e:
            msg = f"Failed to enable autostart: {e}"
            raise AutostartError(msg) from e

    def disable(self) -> None:
        try:
            self._path().unlink(missing_ok=True)
        except OSError as e:
            msg = f"Failed to disable autostart: {e}"
            raise AutostartError(msg) from e

    def snapshot(self) -> Callable[[], None]:
        path = self._path()

        try:
            content = path.read_bytes()
        except FileNotFoundError:
            return self.disable
        except OSError as e:
            msg = f"Failed to read autostart state: {e}"
            raise AutostartError(msg) from e

        def restore() -> None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(path, content)
            except OSError as e:
                msg = f"Failed to restore autostart: {e}"
                raise AutostartError(msg) from e

        return restore

    def render_desktop_entry(self, *, minimized: bool) -> str:
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={APP_NAME}",
            f"Exec={self._exec(minimized=minimized)}",
            "Terminal=false",
            "X-GNOME-Autostart-enabled=true",
        ]

        return "\n".join(lines) + "\n"
