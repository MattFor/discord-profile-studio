import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import font as tkfont

from PIL import ImageTk

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components import icons

# Discord's dark profile colours, cards name every colour by its dark value
CARD = "#232428"
TILE = "#383A40"
TEXT = "#F2F3F5"
MUTED = "#949BA4"
ERROR = "#FA777C"
# The time of a presence
GREEN = "#82BF91"

# What each one becomes in the light theme
LIGHT = {
    CARD: "#FFFFFF",
    TILE: "#E3E5E8",
    TEXT: "#2E3338",
    MUTED: "#5C5E66",
    ERROR: "#B4232A",
    GREEN: "#1F7A3F",
}
# Only light cards have an edge, white alone is too close to the light window
LIGHT_EDGE = "#CDD1D8"
EDGED = "card-edge"
# Of the accent edge around the card open in the editor
OUTLINE = 2

ELLIPSIS = "…"
# Fitted texts remembered per renderer, so a redraw per typed key only measures what changed
MEMO = 512

type Point = tuple[int, int]
# Left, top, right, bottom
type Box = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class Ink:
    fill: str
    font: str


# Draws the items of one card under one tag, so the card can clear exactly what it drew
class Renderer:
    def __init__(self, canvas: tk.Canvas, tag: str) -> None:
        self.canvas: tk.Canvas = canvas
        self.tag: str = tag
        self.outlined: bool = False
        self.memo: dict[tuple[str, str, int, int], list[str]] = {}
        # Drawn icons by canvas item: the name, the size and the dark colour
        self.icons: dict[int, tuple[str, int, str]] = {}
        # Tk drops an image as soon as Python lets go of it
        self.drawn: dict[tuple[str, int, str], ImageTk.PhotoImage] = {}

        # A canvas that is not on screen can miss the theme event, so it catches up once shown
        for event in ("<<ThemeChanged>>", "<Map>"):
            canvas.bind(event, self._recolour, add="+")

    def colour(self, fill: str) -> str:
        return LIGHT.get(fill, fill) if self._light() else fill

    # An item is tagged with its dark colour, so a theme switch can recolour it in place
    def tags(self, fill: str) -> tuple[str, str]:
        return self.tag, fill

    # Wraps at word breaks, at most lines lines, the last cut with an ellipsis; returns the bottom
    def text(self, at: Point, text: str, ink: Ink, width: int, lines: int = 1) -> int:
        shown = self.fit(text, ink.font, width, lines)
        self.canvas.create_text(
            *at,
            text="\n".join(shown),
            fill=self.colour(ink.fill),
            font=ink.font,
            anchor="nw",
            tags=self.tags(ink.fill),
        )

        return at[1] + len(shown) * self.linespace(ink.font)

    def fit(self, text: str, font: str, width: int, lines: int) -> list[str]:
        key = (font, text, width, lines)

        if key not in self.memo:
            if len(self.memo) >= MEMO:
                self.memo.clear()

            self.memo[key] = wrap(self._font(font).measure, text, width, lines)

        return self.memo[key]

    def measure(self, text: str, font: str) -> int:
        return self._font(font).measure(text)

    def linespace(self, font: str) -> int:
        return int(self._font(font).metrics("linespace"))

    def box(self, area: Box, fill: str, radius: int = 0) -> int:
        item = self.canvas.create_polygon(
            *(0, 0, 0, 0, 0, 0),
            fill=self.colour(fill),
            outline="",
            smooth=True,
            tags=self.tags(fill),
        )
        self.reshape(item, area, radius)

        return item

    def disc(self, area: Box, fill: str) -> None:
        self.canvas.create_oval(
            *area, fill=self.colour(fill), outline=self.colour(fill), tags=self.tags(fill)
        )

    def card(self, area: Box, radius: int) -> int:
        item = self.box(area, CARD, radius)
        self.canvas.addtag_withtag(EDGED, item)
        self._draw_edge()

        return item

    # Kept across clear(), so a redraw draws the same edge
    def outline(self, *, shown: bool) -> None:
        self.outlined = shown
        self._draw_edge()

    # A smoothed polygon with doubled corner points is a rounded rectangle
    def reshape(self, item: int, area: Box, radius: int = 0) -> None:
        x0, y0, x1, y1 = area
        r = max(0, min(radius, (x1 - x0) // 2, (y1 - y0) // 2))
        corners = (
            (x0 + r, y0),
            (x1 - r, y0),
            (x1, y0),
            (x1, y0 + r),
            (x1, y1 - r),
            (x1, y1),
            (x1 - r, y1),
            (x0 + r, y1),
            (x0, y1),
            (x0, y1 - r),
            (x0, y0 + r),
            (x0, y0),
        )
        self.canvas.coords(item, *(value for point in corners for value in point))

    def image(self, at: Point, image: ImageTk.PhotoImage) -> None:
        self.canvas.create_image(*at, image=image, anchor="nw", tags=self.tag)

    def icon(self, at: Point, name: str, size: int, fill: str) -> None:
        image = self._icon(name, size, fill)
        item = self.canvas.create_image(*at, image=image, anchor="nw", tags=self.tag)
        self.icons[item] = (name, size, fill)

    def clear(self) -> None:
        self.canvas.delete(self.tag)
        self.icons.clear()

    def _icon(self, name: str, size: int, fill: str) -> ImageTk.PhotoImage:
        look = (name, size, self.colour(fill))

        if look not in self.drawn:
            self.drawn[look] = ImageTk.PhotoImage(icons.draw(*look), master=self.canvas)

        return self.drawn[look]

    def _light(self) -> bool:
        return theme.current(self.canvas) == "light"

    def _edge(self) -> str:
        if self.outlined:
            return theme.colours(self.canvas)["accent"]

        return LIGHT_EDGE if self._light() else ""

    def _draw_edge(self) -> None:
        self.canvas.itemconfigure(
            f"{self.tag}&&{EDGED}",
            outline=self._edge(),
            width=OUTLINE if self.outlined else 1,
        )

    def _recolour(self, _: "tk.Event[tk.Misc]") -> None:
        for fill in LIGHT:
            self.canvas.itemconfigure(f"{self.tag}&&{fill}", fill=self.colour(fill))

        for item, look in self.icons.items():
            self.canvas.itemconfigure(item, image=self._icon(*look))

        self._draw_edge()

    def _font(self, name: str) -> tkfont.Font:
        return tkfont.nametofont(name, root=self.canvas)


def wrap(measure: Callable[[str], int], text: str, width: int, lines: int) -> list[str]:
    # Runs of spaces and line breaks collapse, the way a web page shows them
    words = text.split()
    found: list[str] = []
    line = ""

    for word in words:
        joined = f"{line} {word}" if line else word

        if measure(joined) <= width:
            line = joined
            continue

        if line:
            found.append(line)

        # A word wider than the line, like a long URL, breaks where it overflows
        rest = word

        while measure(rest) > width and len(found) <= lines:
            # At least one character, so wrapping always moves on
            cut = max(1, _longest(measure, rest, width))
            found.append(rest[:cut])
            rest = rest[cut:]

        line = rest

        if len(found) > lines:
            break

    if line:
        found.append(line)

    if len(found) > lines:
        last = found[lines - 1]
        cut = _longest(measure, last, width, ELLIPSIS)
        found = [*found[: lines - 1], last[:cut].rstrip() + ELLIPSIS]

    return found or [""]


# How many characters of text fit in width with suffix after them
def _longest(measure: Callable[[str], int], text: str, width: int, suffix: str = "") -> int:
    low, high = 0, len(text)

    while low < high:
        middle = (low + high + 1) // 2

        if measure(text[:middle].rstrip() + suffix) <= width:
            low = middle
        else:
            high = middle - 1

    return low
