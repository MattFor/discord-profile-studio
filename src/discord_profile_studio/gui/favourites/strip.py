import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.icon_button import IconButton
from discord_profile_studio.gui.components.tooltip import Tooltip

NAME = tr("Favourites")
TIP = tr("Show the favourites")
PADDING = (4, 12, 4, 8)
# Between the arrow, the name and the number under it
GAP = 14


# What is left of the favourites while they are folded: their name, written upwards, which is one
# tall button with the arrow over it
class FavouritesStrip(ttk.Frame):
    button: IconButton
    name: tk.Canvas

    def __init__(self, master: tk.Misc, unfold: Callable[[], None]) -> None:
        super().__init__(master, style="Sidebar.TFrame", padding=PADDING)
        self.unfold = unfold
        self.count = ""
        self.hovered = False

    def build(self) -> None:
        self.button = IconButton(self, icons.UNFOLD, TIP, self.unfold)
        self.button.pack(fill="x")
        # As wide as the frame lets it be
        self.name = tk.Canvas(self, width=1, height=1, borderwidth=0, highlightthickness=0)
        self.name.pack(fill="both", expand=True)
        Tooltip(self.name, TIP)

        for part in (self, self.name):
            part.bind("<Button-1>", lambda _: self.unfold(), add="+")
            part.bind("<Enter>", lambda _: self._hover(hovered=True), add="+")
            part.bind("<Leave>", lambda _: self._hover(hovered=False), add="+")

        self.name.bind("<Configure>", lambda _: self._draw())
        self.bind("<<ThemeChanged>>", lambda _: self._draw())
        # Aqua sends no theme event to a strip that is not in the window
        self.bind("<Map>", lambda _: self._draw())

    def set_count(self, count: int) -> None:
        self.count = str(count) if count else ""
        self._draw()

    def _hover(self, *, hovered: bool) -> None:
        self.hovered = hovered
        self._draw()

    def _draw(self) -> None:
        colours, canvas = theme.colours(self), self.name
        middle = canvas.winfo_width() // 2
        canvas.configure(background=colours["sidebar"])
        canvas.delete("all")
        # Turned, its right end is its upper one
        name = canvas.create_text(
            middle,
            GAP,
            text=NAME,
            angle=90,
            anchor="e",
            font=theme.HEADING_FONT,
            fill=colours["heading" if self.hovered else "text"],
        )
        canvas.create_text(
            middle,
            canvas.bbox(name)[3] + GAP,
            text=self.count,
            anchor="n",
            font=theme.SMALL_FONT,
            fill=colours["muted"],
        )
