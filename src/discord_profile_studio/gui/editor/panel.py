import tkinter as tk
from contextlib import nullcontext
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components.tabs import Tabs
from discord_profile_studio.gui.editor.sections.account import AccountSection
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.editor.sections.profile import ProfileSection
from discord_profile_studio.gui.editor.sections.rpc import RpcSection
from discord_profile_studio.gui.editor.sections.widgets import WidgetsSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tokens import Guard, TokenAccess

# In tab order, the first one is open at the start
SECTIONS: tuple[type[EditorSection], ...] = (
    RpcSection,
    WidgetsSection,
    ProfileSection,
    AccountSection,
)
TITLES = {
    Section.RPC: tr("Presence"),
    Section.WIDGETS: tr("Widgets"),
    Section.PROFILE: tr("Profile"),
    Section.ACCOUNT: tr("Account"),
}
# The tab that edits each part of a favourite
TAB_OF = {
    "presence": Section.RPC,
    "tags": Section.RPC,
    "widgets": Section.WIDGETS,
    "profile": Section.PROFILE,
}
# Clam keeps 2 px around a tab, taken back so the form ends level with the other columns
TAB_PADDING = (-2, 8, -2, -2)


class EditorPanel(ttk.Frame):
    notebook: Tabs

    def __init__(self, master: tk.Misc, state: AppState, guard: Guard = nullcontext) -> None:
        super().__init__(master)
        self.state_store = state
        self.tokens = TokenAccess(self, guard)
        self.guard: Guard = guard
        self.sections: dict[Section, EditorSection] = {}

    def build(self) -> None:
        self.notebook = Tabs(self)
        self.notebook.pack(fill="both", expand=True)

        for kind in SECTIONS:
            section = kind(self.notebook, self.state_store, self.tokens, self.guard)
            section.build()
            self.notebook.add(section, text=TITLES[section.section], padding=TAB_PADDING)
            self.sections[section.section] = section

    def show(self, section: Section) -> None:
        self.notebook.select(self.sections[section])

    def read(self) -> None:
        for section in self.sections.values():
            section.read()

    def write(self) -> None:
        for section in self.sections.values():
            section.write()
