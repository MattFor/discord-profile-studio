import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import font as tkfont

from PIL import ImageTk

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
        self.memo: dict[tuple[str, str, int, int], list[str]] = {}

    # Wraps at word breaks, at most lines lines, the last cut with an ellipsis; returns the bottom
    def text(self, at: Point, text: str, ink: Ink, width: int, lines: int = 1) -> int:
        shown = self.fit(text, ink.font, width, lines)
        self.canvas.create_text(
            *at, text="\n".join(shown), fill=ink.fill, font=ink.font, anchor="nw", tags=self.tag
        )

        return at[1] + len(shown) * self.linespace(ink.font)

    def fit(self, text: str, font: str, width: int, lines: int) -> list[str]:
        key = (font, text, width, lines)

        if key not in self.memo:
            if len(self.memo) >= MEMO:
                self.memo.clear()

            self.memo[key] = wrap(self._font(font).measure, text, width, lines)

        return self.memo[key]

    def linespace(self, font: str) -> int:
        return int(self._font(font).metrics("linespace"))

    def box(self, area: Box, fill: str, radius: int = 0) -> int:
        item = self.canvas.create_polygon(
            0, 0, 0, 0, 0, 0, fill=fill, outline="", smooth=True, tags=self.tag
        )
        self.reshape(item, area, radius)

        return item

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

    def clear(self) -> None:
        self.canvas.delete(self.tag)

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
