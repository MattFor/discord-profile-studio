from abc import ABC, abstractmethod
from pathlib import Path


class MenuEntry(ABC):
    # Replaces an older entry
    @abstractmethod
    def install(self) -> Path: ...

    # False when there was none
    @abstractmethod
    def remove(self) -> bool: ...
