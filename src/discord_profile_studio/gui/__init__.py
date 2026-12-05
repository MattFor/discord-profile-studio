import importlib
from typing import Any

__all__ = ["Application", "run"]


# Lazy, so the controller and state import without Tk; by name, so no import cycle
def __getattr__(name: str) -> Any:
    if name in __all__:
        return getattr(importlib.import_module("discord_profile_studio.gui.app"), name)

    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
