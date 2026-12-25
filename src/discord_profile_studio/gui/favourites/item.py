import tkinter as tk
from tkinter import font as tkfont, ttk

from discord_profile_studio.models.favourite import Favourite

UNSAVED = " *"
ELLIPSIS = "\N{HORIZONTAL ELLIPSIS}"
MARKER_WIDTH = 3
# Keeps the square parts inside the rounded row and its focus ring
INSET = (5, 6)
PADDING = (5, 1, 3, 1)
# A label keeps two pixels free on each side of its text
SLACK = 4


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
        super().__init__(master, style="Favourite.TFrame", padding=INSET)
        self.favourite = favourite
        self.selected = False
        self.active = False
        self.focused = False
        self.unsaved = False
        self.parts: list[ttk.Widget] = []

    def build(self) -> None:
        self.marker = ttk.Frame(self, style="FavouriteMarker.TFrame", width=MARKER_WIDTH)
        self.marker.pack(side="left", fill="y")
        self.body = ttk.Frame(self, style="FavouriteBody.TFrame", padding=PADDING)
        self.body.pack(side="left", fill="both", expand=True)
        self.name_label = ttk.Label(self.body, style="Favourite.TLabel", anchor="w")
        self.name_label.pack(fill="x")
        self.tags_label = None

        if self.favourite.tags:
            self.tags_label = ttk.Label(self.body, style="FavouriteTags.TLabel", anchor="w")
            self.tags_label.pack(fill="x")

        self.parts = [self, self.marker, self.body, self.name_label]

        if self.tags_label is not None:
            self.parts.append(self.tags_label)

        self.body.bind("<Configure>", lambda _: self.fit())
        self.fit()

    @property
    def text(self) -> str:
        return self.favourite.name + (UNSAVED if self.unsaved else "")

    # Long lines end in an ellipsis instead of running under the pane's edge
    def fit(self) -> None:
        width = self.body.winfo_width() - PADDING[0] - PADDING[2] - SLACK
        font = self._font("Favourite.TLabel")
        self.name_label.configure(text=shorten(self.text, font, width))

        if self.tags_label is not None:
            tags, font = ", ".join(self.favourite.tags), self._font("FavouriteTags.TLabel")
            self.tags_label.configure(text=shorten(tags, font, width))

    def _font(self, style: str) -> tkfont.Font:
        name = str(ttk.Style(self).lookup(style, "font") or "TkDefaultFont")

        try:
            return tkfont.nametofont(name, root=self)
        except tk.TclError:
            return tkfont.nametofont("TkDefaultFont", root=self)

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
