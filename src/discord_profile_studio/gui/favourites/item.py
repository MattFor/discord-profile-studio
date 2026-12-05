import tkinter as tk
from tkinter import font as tkfont, ttk

from discord_profile_studio.models.favourite import Favourite

UNSAVED = " *"
ELLIPSIS = "\N{HORIZONTAL ELLIPSIS}"
MARKER_WIDTH = 3
PADDING = (8, 3, 8, 3)


def shorten(text: str, font: tkfont.Font, width: int) -> str:
    if width <= 0 or font.measure(text) <= width:
        return text

    while text and font.measure(text + ELLIPSIS) > width:
        text = text[:-1]

    return text.rstrip() + ELLIPSIS


# One row: a bar marking the loaded favourite, the name, its tags in small grey text below
class FavouriteItem(ttk.Frame):
    marker: ttk.Frame
    body: ttk.Frame
    name_label: ttk.Label
    tags_label: ttk.Label | None

    def __init__(self, master: tk.Misc, favourite: Favourite) -> None:
        super().__init__(master, style="Favourite.TFrame")
        self.favourite = favourite
        self.selected = False
        self.active = False
        self.focused = False
        self.unsaved = False
        self.parts: list[ttk.Widget] = []

    def build(self) -> None:
        self.marker = ttk.Frame(self, style="FavouriteMarker.TFrame", width=MARKER_WIDTH)
        self.marker.pack(side="left", fill="y")
        self.body = ttk.Frame(self, style="Favourite.TFrame", padding=PADDING)
        self.body.pack(side="left", fill="both", expand=True)
        self.name_label = ttk.Label(self.body, style="Favourite.TLabel", anchor="w")
        self.name_label.pack(fill="x")
        self.tags_label = None

        if self.favourite.tags:
            self.tags_label = ttk.Label(
                self.body, text=", ".join(self.favourite.tags), style="FavouriteTags.TLabel"
            )
            self.tags_label.pack(fill="x")

        self.parts = [self, self.marker, self.body, self.name_label]

        if self.tags_label is not None:
            self.parts.append(self.tags_label)

        self.body.bind("<Configure>", lambda _: self.fit())
        self.fit()

    @property
    def text(self) -> str:
        return self.favourite.name + (UNSAVED if self.unsaved else "")

    # Long names end in an ellipsis instead of running under the pane's edge
    def fit(self) -> None:
        name = str(ttk.Style(self).lookup("Favourite.TLabel", "font") or "TkDefaultFont")

        try:
            font = tkfont.nametofont(name, root=self)
        except tk.TclError:
            font = tkfont.nametofont("TkDefaultFont", root=self)

        width = self.body.winfo_width() - PADDING[0] - PADDING[2]
        self.name_label.configure(text=shorten(self.text, font, width))

    def set_selected(self, *, selected: bool) -> None:
        self.selected = selected
        self._paint()

    def set_active(self, *, active: bool, focused: bool = False) -> None:
        self.active = active
        self.focused = active and focused
        self._paint()

    def set_unsaved(self, *, unsaved: bool) -> None:
        if unsaved != self.unsaved:
            self.unsaved = unsaved
            self.fit()

    def _paint(self) -> None:
        flags = [
            "selected" if self.selected else "!selected",
            "active" if self.active else "!active",
            "focus" if self.focused else "!focus",
        ]

        for part in self.parts:
            part.state(flags)
