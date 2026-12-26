import queue
import tkinter as tk
from collections import deque
from tkinter import ttk

from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.core import activity
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.tooltip import Tooltip

PADDING = (16, 8)
PRESENCE_TIP = tr("Rich Presence runs in a background process and stays on after the window closes")
QUIET = tr("No requests yet")
# Calls the console's tip lists
KEPT = 8
CONSOLE_MS = 200


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


# A message over the last request on the left, then the background presence and the window's buttons
class StatusBar(ttk.Frame):
    message_label: ttk.Label
    console_label: ttk.Label
    presence_label: ttk.Label
    dot: ttk.Label
    buttons: ttk.Frame

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, style="Header.TFrame")
        self.message = tk.StringVar()
        self.console = tk.StringVar(value=QUIET)
        self.presence = tk.StringVar()
        self.connected = tk.BooleanVar(value=False)
        self.error = False
        # Requests run on other threads, which must not touch Tk
        self.calls: queue.SimpleQueue[activity.Call] = queue.SimpleQueue()
        self.recent: deque[str] = deque(maxlen=KEPT)

    def build(self) -> None:
        row = ttk.Frame(self, padding=PADDING, style="Header.TFrame")
        row.pack(fill="x")

        # Packed first, so a long message is the one that gets cut
        self.buttons = ttk.Frame(row, style="Header.TFrame")
        self.buttons.pack(side="right", padx=(12, 0))
        self.presence_label = ttk.Label(row, textvariable=self.presence, style="Header.TLabel")
        self.presence_label.pack(side="right", padx=(6, 0))
        self.dot = ttk.Label(row, text="\N{BLACK CIRCLE}", style="Header.TLabel")

        lines = ttk.Frame(row, style="Header.TFrame")
        lines.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.message_label = ttk.Label(lines, textvariable=self.message, anchor="w")
        self.console_label = ttk.Label(
            lines, textvariable=self.console, anchor="w", style="Console.TLabel"
        )
        self.console_label.pack(fill="x", expand=True)
        self.set_message(self.message.get(), error=self.error)
        # Room for both, so the window does not move when a message comes
        labels = (self.message_label, self.console_label)
        lines.configure(height=sum(label.winfo_reqheight() for label in labels))
        lines.pack_propagate(flag=False)
        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        self._recolour()

        # The whole text, for a message cut by a narrow window
        Tooltip(self.message_label, self.message.get)
        Tooltip(self.console_label, lambda: "\n".join(self.recent) or QUIET, wrap=0)
        Tooltip(self.presence_label, PRESENCE_TIP)

        silence = activity.listen(self.calls.put)
        self.bind("<Destroy>", lambda e: silence() if e.widget is self else None, add="+")
        self._follow()

    def set_message(self, text: str, *, error: bool = False) -> None:
        self.error = error
        self.message.set(sentence(text))
        style = "Message.Error.TLabel" if error else "Message.TLabel"
        self.message_label.configure(style=style)

        # Without a message the console has the row to itself
        if text:
            self.message_label.pack(fill="x", before=self.console_label)
        else:
            self.message_label.pack_forget()

    def set_presence(self, text: str, *, connected: bool) -> None:
        self.presence.set(text)
        self.connected.set(connected)
        self.presence_label.configure(style="Message.TLabel" if connected else "Header.TLabel")

        if connected:
            self.dot.pack(side="right", after=self.presence_label)
        else:
            self.dot.pack_forget()

    def _follow(self) -> None:
        while not self.calls.empty():
            # Nothing secret belongs in a path, but anything that looks like a token goes
            line = scrub(str(self.calls.get()))
            self.recent.append(line)
            self.console.set(line)

        self.after(CONSOLE_MS, self._follow)

    def _recolour(self) -> None:
        self.dot.configure(foreground=theme.colours(self)["online"])
