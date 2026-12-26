from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import override

from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.core.paths import write_atomic
from discord_profile_studio.system.autostart.base import AutostartBackend


# A login entry that is a file in a folder that the system reads
class FileAutostart(AutostartBackend, ABC):
    @abstractmethod
    def _path(self) -> Path: ...

    @abstractmethod
    def _render(self, *, minimized: bool) -> str | bytes: ...

    @override
    def enabled(self) -> bool:
        return self._path().exists()

    @override
    def enable(self, *, minimized: bool = True) -> None:
        self._write(self._render(minimized=minimized), "enable")

    @override
    def disable(self) -> None:
        try:
            self._path().unlink(missing_ok=True)
        except OSError as e:
            msg = f"Failed to disable autostart: {e}"
            raise AutostartError(msg) from e

    @override
    def snapshot(self) -> Callable[[], None]:
        try:
            content = self._path().read_bytes()
        except FileNotFoundError:
            return self.disable
        except OSError as e:
            msg = f"Failed to read autostart state: {e}"
            raise AutostartError(msg) from e

        return lambda: self._write(content, "restore")

    def _write(self, content: str | bytes, action: str) -> None:
        path = self._path()

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, content)
        except OSError as e:
            msg = f"Failed to {action} autostart: {e}"
            raise AutostartError(msg) from e
