import tkinter as tk

from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite


class HoverPreview:
    def __init__(self, owner: tk.Misc, state: AppState, delay_ms: int) -> None:
        self.owner: tk.Misc = owner
        self.state_store = state
        self.delay_ms = delay_ms
        self.pending: str | None = None

    def enter(self, favourite: Favourite | None) -> None:
        self._schedule(favourite)

    def leave(self) -> None:
        # Delayed too, so crossing to the next entry never flashes the current favourite
        self._schedule(None)

    def cancel(self) -> None:
        if self.pending is not None:
            self.owner.after_cancel(self.pending)
            self.pending = None

    # At once, for entries that are about to vanish
    def clear(self) -> None:
        self.cancel()

        if self.state_store.hovered is not None:
            self.state_store.set_hovered(None)

    def _schedule(self, favourite: Favourite | None) -> None:
        self.cancel()
        self.pending = self.owner.after(self.delay_ms, self._show, favourite)

    def _show(self, favourite: Favourite | None) -> None:
        self.pending = None

        if self.state_store.hovered is not favourite:
            self.state_store.set_hovered(favourite)
