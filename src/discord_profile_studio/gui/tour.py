import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import theme
from discord_profile_studio.gui.motion import SLIDE_MS, Motion, between

WRAP = 320
PADDING = 16
LINE = 2
# Between a part and the ring around it, and between the ring and the card
ROOM = 4
GAP = 14
MARGIN = 12

# Left, top, right and bottom in the window
type Box = tuple[int, int, int, int]
type Size = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Stop:
    title: str
    text: str
    # The part the step is about, None for the whole window. It may also give a box
    part: Callable[[], tk.Misc | Box] | None = None


# Beside the part, on the first side with room for the card, and in the middle of a whole window
def beside(part: Box, card: Size, window: Size) -> tuple[int, int]:
    left, top, right, bottom = part
    width, height = card

    if part == (0, 0, *window):
        return (right - width) // 2, (bottom - height) // 2

    def inside(x: int, y: int) -> tuple[int, int]:
        return (
            max(MARGIN, min(x, window[0] - width - MARGIN)),
            max(MARGIN, min(y, window[1] - height - MARGIN)),
        )

    if right + GAP + width + MARGIN <= window[0]:
        return inside(right + GAP, top)

    if left - GAP - width >= MARGIN:
        return inside(left - GAP - width, top)

    above, below = top - GAP - height, bottom + GAP
    # Without room for all of it, it covers the least of the part from below
    fits_above = below + height + MARGIN > window[1] and above >= MARGIN
    return inside(left, above if fits_above else below)


# The quick guide: a ring that goes from part to part of the window, with a card that explains it.
# It lies in the window, which stays usable
class Tour:
    def __init__(self, window: tk.Tk, stops: Sequence[Stop], ended: Callable[[], None]) -> None:
        self.window = window
        self.stops = stops
        self.ended = ended
        self.step = 0
        self.title = tk.StringVar(window)
        self.text = tk.StringVar(window)
        self.place = tk.StringVar(window)
        accent = theme.colours(window)["accent"]
        self.ring = [tk.Frame(window, background=accent) for _ in range(4)]
        self.card = tk.Frame(window, background=accent, padx=LINE, pady=LINE)
        self.motion = Motion(self.card)
        # Where the ring and the card are drawn now
        self.at: tuple[int, ...] = ()
        self._build()

    def _build(self) -> None:
        body = ttk.Frame(self.card, style="Panel.TFrame", padding=PADDING)
        body.pack(fill="both", expand=True)
        ttk.Label(body, textvariable=self.title, style="Panel.Title.TLabel").pack(anchor="w")
        ttk.Label(
            body, textvariable=self.text, style="Panel.TLabel", wraplength=WRAP, justify="left"
        ).pack(anchor="w", pady=(6, 14))
        # Keeps the card as wide on every step
        row = ttk.Frame(body, style="Panel.TFrame", width=WRAP)
        row.pack(fill="x")
        ttk.Label(row, textvariable=self.place, style="Panel.Muted.TLabel").pack(side="left")
        self.next = ttk.Button(row, style="Panel.Accent.TButton", command=self.forward)
        self.back = ttk.Button(row, text=tr("Back"), style="Panel.TButton", command=self.backward)
        self.skip = ttk.Button(row, text=tr("Skip"), style="Panel.TButton", command=self.end)

        for button in (self.next, self.back, self.skip):
            button.bind("<Escape>", lambda _: self.end())
            button.bind("<Return>", lambda _, button=button: button.invoke())

        self.card.bind("<<ThemeChanged>>", lambda _: self._recolour())

    def start(self) -> None:
        self._show(0)

    def forward(self) -> None:
        if self.step == len(self.stops) - 1:
            self.end()
        else:
            self._show(self.step + 1)

    def backward(self) -> None:
        self._show(self.step - 1)

    def end(self) -> None:
        for part in (*self.ring, self.card):
            part.destroy()

        self.ended()

    # The part moved, or went out of sight
    def follow(self) -> None:
        self.motion.finish()
        self._draw(self._goal())

    def _show(self, step: int) -> None:
        self.step = step
        stop, last = self.stops[step], len(self.stops) - 1
        self.title.set(stop.title)
        self.text.set(stop.text)
        self.place.set(tr("{size} of {maximum}", size=step + 1, maximum=last + 1))
        self.next.configure(text=tr("Done") if step == last else tr("Next"))

        for button, shown in ((self.next, True), (self.back, step > 0), (self.skip, step < last)):
            button.pack_forget()

            if shown:
                button.pack(side="right", padx=(8, 0))

        self.next.focus_set()
        goal = self._goal()
        start = self.at or goal
        self.motion.run(
            lambda part: self._draw(
                tuple(round(between(a, b, part)) for a, b in zip(start, goal, strict=True))
            ),
            SLIDE_MS,
        )

    def _goal(self) -> tuple[int, ...]:
        window = self.window
        window.update_idletasks()
        size = (window.winfo_width(), window.winfo_height())
        find = self.stops[self.step].part
        found = find() if find is not None else None
        box = (0, 0, *size)

        if isinstance(found, tuple):
            box = found
        elif found is not None and found.winfo_viewable():
            left = found.winfo_rootx() - window.winfo_rootx() - ROOM
            top = found.winfo_rooty() - window.winfo_rooty() - ROOM
            right = left + found.winfo_width() + 2 * ROOM
            bottom = top + found.winfo_height() + 2 * ROOM
            box = (max(left, 0), max(top, 0), min(right, size[0]), min(bottom, size[1]))

        card = (self.card.winfo_reqwidth(), self.card.winfo_reqheight())
        return *box, *beside(box, card, size)

    def _draw(self, at: tuple[int, ...]) -> None:
        self.at = at
        left, top, right, bottom, x, y = at
        width, height = right - left, bottom - top
        sides = (
            (left, top, width, LINE),
            (left, bottom - LINE, width, LINE),
            (left, top, LINE, height),
            (right - LINE, top, LINE, height),
        )

        for line, (a, b, across, down) in zip(self.ring, sides, strict=True):
            line.place(x=a, y=b, width=across, height=down)
            line.lift()

        self.card.place(x=x, y=y)
        self.card.lift()

    def _recolour(self) -> None:
        accent = theme.colours(self.window)["accent"]

        for part in (*self.ring, self.card):
            part.configure(background=accent)
