from abc import ABC, abstractmethod

APP_NAME = "DiscordProfileStudio"
START_MINIMIZED = "--minimized"
# Without the gui-script, the package runs through the CLI and needs its gui command
MODULE_COMMAND = "-m discord_profile_studio gui"


class AutostartBackend(ABC):
    @abstractmethod
    def enabled(self) -> bool: ...

    @abstractmethod
    def enable(self, *, minimized: bool = True) -> None: ...

    @abstractmethod
    def disable(self) -> None: ...
