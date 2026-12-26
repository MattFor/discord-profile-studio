import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.motion import Motion, between

# Where the theme draws the stroke in a tab: from its sides, and up from its lower edge
INSET = 4
RAISED = shapes.STROKE + 2
# Any line that crosses the names of the tabs
ACROSS = 12

type Span = tuple[int, int]


# The brush stroke under the open tab is pulled over to the next one. At rest the theme draws it
class Tabs(ttk.Notebook):
    image: ImageTk.PhotoImage

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.motion = Motion(self)
        self.brush = tk.Label(self, borderwidth=0, highlightthickness=0)
        self.opened = 0
        # Where the stroke is while it moves
        self.drawn: Span = (0, 0)
        self.bind("<<NotebookTabChanged>>", lambda _: self._pull(), add="+")

    # The left and the right edge of a tab, which Tk only tells point by point
    def span(self, tab: int) -> Span:
        inside = [x for x in range(self.winfo_width()) if self._at(x, ACROSS) == tab]
        return (inside[0], inside[-1] + 1) if inside else (0, 0)

    def bottom(self) -> int:
        below = range(ACROSS, self.winfo_height())
        return next((y for y in below if self._at(ACROSS, y) is None), 0)

    def _at(self, x: int, y: int) -> int | None:
        found = str(self.tk.call(self, "index", f"@{x},{y}"))
        return int(found) if found.isdigit() else None

    def _pull(self) -> None:
        old, self.opened = self.opened, self.index("current")
        left, right = self.span(self.opened)
        start, end = self.drawn, (left + INSET, right - INSET)

        if not self.motion.running:
            left, right = self.span(old)
            start = (left + INSET, right - INSET)

        if start == end:
            return

        colours, y = theme.colours(self), self.bottom() - RAISED
        self.brush.configure(background=colours["background"])
        ahead = end[0] > start[0]
        self.state(["alternate"])

        # The end in front hurries, so the stroke grows on its way and shrinks where it stops
        def step(part: float) -> None:
            late = part * part
            x = round(between(start[0], end[0], late if ahead else part))
            width = max(round(between(start[1], end[1], part if ahead else late)) - x, 1)
            self.drawn = (x, x + width)
            self.image = ImageTk.PhotoImage(shapes.stroke(width, colours["paint"]), master=self)
            self.brush.configure(image=self.image)
            self.brush.place(x=x, y=y, width=width, height=shapes.STROKE)

        def rest() -> None:
            self.brush.place_forget()
            self.state(["!alternate"])

        self.motion.run(step, done=rest)
