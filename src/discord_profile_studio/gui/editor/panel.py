import tkinter as tk
from contextlib import nullcontext
from tkinter import ttk

from discord_profile_studio.gui.editor.sections.account import AccountSection
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.editor.sections.rpc import RpcSection
from discord_profile_studio.gui.editor.sections.widgets import WidgetsSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tokens import Guard, TokenAccess

# In tab order, the first one is open at the start
SECTIONS: tuple[type[EditorSection], ...] = (RpcSection, WidgetsSection, AccountSection)
TITLES = {Section.RPC: "Presence", Section.WIDGETS: "Widgets", Section.ACCOUNT: "Account"}


class EditorPanel(ttk.Frame):
    notebook: ttk.Notebook

    def __init__(self, master: tk.Misc, state: AppState, guard: Guard = nullcontext) -> None:
        super().__init__(master)
        self.state_store = state
        self.tokens = TokenAccess(self, guard)
        self.guard: Guard = guard
        self.sections: dict[Section, EditorSection] = {}

    def build(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        for kind in SECTIONS:
            section = kind(self.notebook, self.state_store, self.tokens, self.guard)
            section.build()
            self.notebook.add(section, text=TITLES[section.section], padding=8)
            self.sections[section.section] = section

    def show(self, section: Section) -> None:
        self.notebook.select(self.sections[section])

    def read(self) -> None:
        for section in self.sections.values():
            section.read()

    def write(self) -> None:
        for section in self.sections.values():
            section.write()
