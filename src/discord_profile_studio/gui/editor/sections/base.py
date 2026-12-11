import tkinter as tk
from abc import abstractmethod
from contextlib import nullcontext
from tkinter import ttk

from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tokens import Guard, TokenAccess


class EditorSection(ttk.Frame):
    section: Section

    def __init__(
        self,
        master: tk.Misc,
        state: AppState,
        tokens: TokenAccess | None = None,
        guard: Guard = nullcontext,
    ) -> None:
        super().__init__(master)
        self.state_store = state
        # Shared by the sections of one window, a section built alone gets its own
        self.tokens = tokens or TokenAccess(self, guard)
        self.guard: Guard = guard

    @abstractmethod
    def build(self) -> None: ...

    @abstractmethod
    def read(self) -> None: ...

    @abstractmethod
    def write(self) -> None: ...
