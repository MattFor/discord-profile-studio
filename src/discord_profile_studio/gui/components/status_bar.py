import tkinter as tk
from tkinter import ttk

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.tooltip import Tooltip

PADDING = (16, 10)
PRESENCE_TIP = "Rich Presence runs in a background process and stays on after the window closes"


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


# A message on the left, then the state of the background presence and the window's buttons
class StatusBar(ttk.Frame):
    message_label: ttk.Label
    presence_label: ttk.Label
    dot: ttk.Label
    buttons: ttk.Frame

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.message = tk.StringVar()
        self.presence = tk.StringVar()
        self.connected = tk.BooleanVar(value=False)
        self.error = False

    def build(self) -> None:
        ttk.Separator(self, orient="horizontal").pack(side="top", fill="x")
        row = ttk.Frame(self, padding=PADDING)
        row.pack(fill="x")

        # Packed first, so a long message is the one that gets cut
        self.buttons = ttk.Frame(row)
        self.buttons.pack(side="right", padx=(12, 0))
        self.presence_label = ttk.Label(row, textvariable=self.presence, style="Muted.TLabel")
        self.presence_label.pack(side="right", padx=(6, 0))
        self.dot = ttk.Label(row, text="\N{BLACK CIRCLE}")
        self.message_label = ttk.Label(row, textvariable=self.message, anchor="w")
        self.message_label.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        self._recolour()

        # The whole text, for a message cut by a narrow window
        Tooltip(self.message_label, self.message.get)
        Tooltip(self.presence_label, PRESENCE_TIP)

    def set_message(self, text: str, *, error: bool = False) -> None:
        self.error = error
        self.message.set(sentence(text))
        self.message_label.configure(style="Error.TLabel" if error else "TLabel")

    def set_presence(self, text: str, *, connected: bool) -> None:
        self.presence.set(text)
        self.connected.set(connected)
        self.presence_label.configure(style="TLabel" if connected else "Muted.TLabel")

        if connected:
            self.dot.pack(side="right", after=self.presence_label)
        else:
            self.dot.pack_forget()

    def _recolour(self) -> None:
        self.dot.configure(foreground=theme.palette(theme.current(self))["online"])
