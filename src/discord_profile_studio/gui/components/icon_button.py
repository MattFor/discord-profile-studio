import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from PIL import ImageTk

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.tooltip import Tooltip

SIZE = 16


# Lies on the sidebar, and draws its icon again in the colours of a new theme
class IconButton(ttk.Button):
    def __init__(self, master: tk.Misc, icon: str, tip: str, command: Callable[[], None]) -> None:
        super().__init__(master, style="Sidebar.Toolbutton", command=command)
        self.icon = icon
        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        self._recolour()
        Tooltip(self, tip)

    def _recolour(self) -> None:
        drawn = icons.draw(self.icon, SIZE, theme.colours(self)["muted"])
        # Tk keeps no reference to it
        self.image = ImageTk.PhotoImage(drawn, master=self)
        self.configure(image=self.image)
