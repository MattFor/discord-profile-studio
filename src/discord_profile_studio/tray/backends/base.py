from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from discord_profile_studio.tray.menu import TrayMenu


class TrayBackend(ABC):
    name: str
    # Opens the menu at a place on the screen, for a tray that has no menu of its own
    popup: Callable[[int, int], None] | None = None

    def open_popup(self, x: int, y: int) -> None:
        if self.popup is not None:
            self.popup(x, y)

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None: ...

    @abstractmethod
    def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    # False where the icon cannot show a notification
    def notify(self, title: str, message: str) -> bool:  # noqa: ARG002
        return False
