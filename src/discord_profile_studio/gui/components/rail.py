import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from tkinter import font as tkfont, ttk

from PIL import Image, ImageChops, ImageTk

from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.scrollable import X11_WHEEL_EVENTS
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.favourites.item import shorten

WIDTH = 204
HEIGHT = 300
# Of the outer corners, on the left side only
RADIUS = 14
TOP = 14
GAP = 8
ROW = 50
BADGE = 46
BADGE_LEFT = 14
BADGE_RADIUS = 15
GLYPH = 22
# From the badge to the outer edge of the red ring
RING = 5
TEXT_LEFT = BADGE_LEFT + BADGE + 12
TEXT_RIGHT = 14
MARKER = 4
MARKER_OPEN = 38
MARKER_HOVER = 18
# Between the rail's sides and the outline of the row the keyboard is on
OUTLINE = 6
CORNERS = ("top_corner", "bottom_corner")
SCROLLBAR = "Rail.Vertical.TScrollbar"


@dataclass(frozen=True, slots=True)
class RailItem:
    key: str
    title: str
    summary: str = ""
    icon: str = ""
    problem: bool = False
    add: bool = False
    group: str = ""


def initials(title: str) -> str:
    return "".join(word[0] for word in title.split()[:2]).upper() or "?"


# The rail is one widget, so the tip follows the pointer and not the widget's edge
class _RowTip(Tooltip):
    def _position(self, window: tk.Toplevel) -> tuple[int, int]:
        x, _ = super()._position(window)
        pointer, height = self.widget.winfo_pointery(), window.winfo_reqheight()
        below = pointer + 20
        fits = below + height <= self.widget.winfo_screenheight()
        return x, below if fits else pointer - height - GAP


# All rows are drawn on one canvas, which holds the focus whatever happens to the items
class Rail(ttk.Frame):
    selected: str | None
    canvas: tk.Canvas
    scrollbar: ttk.Scrollbar
    tip: Tooltip
    colours: dict[str, str]
    title_font: tkfont.Font
    small_font: tkfont.Font
    row: int
    total: int

    def __init__(self, master: tk.Misc, on_select: Callable[[str], None]) -> None:
        super().__init__(master, style="Rail.TFrame", width=WIDTH, height=HEIGHT)
        self.on_select = on_select
        self.selected = None
        self.items: list[RailItem] = []
        self.tops: list[int] = []
        self.cursor: str | None = None
        self.hover: int | None = None
        self.pressed: int | None = None
        self.pointer: int | None = None
        self.locked = False
        self.focused = False
        # A click needs no outline, the row it opened is marked anyway
        self.by_mouse = False
        self.theme = ""
        self.seen = (0, 0)
        self.images: dict[tuple[object, ...], ImageTk.PhotoImage] = {}

    def build(self) -> None:
        # The scrollbar takes its room from the rows, the rail keeps its width
        self.pack_propagate(flag=False)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, takefocus=1)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self._scroll_to)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.tip = _RowTip(self.canvas, self._tip_text)
        self._bind_events()
        self._recolour()

    def set_items(self, items: Sequence[RailItem]) -> None:
        old, self.items = self.items, list(items)
        keys = [item.key for item in self.items]

        if self.selected not in keys:
            self.selected = None

        if self.cursor is not None and self.cursor not in keys:
            index = [item.key for item in old].index(self.cursor)
            self.cursor = keys[min(index, len(keys) - 1)] if keys else None

        if [(i.key, i.group) for i in old] != [(i.key, i.group) for i in self.items]:
            self._draw()
            return

        for index, (before, after) in enumerate(zip(old, self.items, strict=True)):
            if before != after:
                self._paint(index)

    def select(self, key: str) -> None:
        index = [item.key for item in self.items].index(key)
        self.selected = self.cursor = key
        self._paint_all()
        self._reveal(index)

    def lock(self, *, locked: bool) -> None:
        self.locked = locked
        self.pressed = None
        self._track()
        self._paint_all()

    def _bind_events(self) -> None:
        canvas = self.canvas
        keys: dict[str, Callable[[], None]] = {
            "<Up>": lambda: self._move(-1),
            "<Down>": lambda: self._move(1),
            "<Home>": lambda: self._move(-len(self.items)),
            "<End>": lambda: self._move(len(self.items)),
            "<Return>": self._open,
            "<KP_Enter>": self._open,
            "<space>": self._open,
        }

        for sequence, action in keys.items():
            canvas.bind(sequence, lambda _, action=action: self._key(action))

        canvas.bind("<FocusIn>", lambda _: self._focus(focused=True))
        canvas.bind("<FocusOut>", lambda _: self._focus(focused=False))
        # Added, the tooltip listens to the same events
        canvas.bind("<Enter>", lambda e: self._track(e.y), add="+")
        canvas.bind("<Motion>", lambda e: self._track(e.y), add="+")
        canvas.bind("<Leave>", lambda _: self._leave(), add="+")
        canvas.bind("<ButtonPress-1>", lambda e: self._press(e.y), add="+")
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<MouseWheel>", lambda e: self._scroll(-1 if e.delta > 0 else 1))

        if str(self.tk.call("tk", "windowingsystem")) == "x11":
            for sequence, step in zip(X11_WHEEL_EVENTS, (-1, 1), strict=True):
                canvas.bind(sequence, lambda _, step=step: self._scroll(step))

        canvas.bind("<Configure>", lambda e: self._resize(e.width, e.height))
        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        # Aqua sends no theme event to a hidden tab
        self.bind("<Map>", lambda _: self._recolour())

    def _recolour(self) -> None:
        name = theme.current(self)

        # Any change to any style sends the event, the one below included
        if name == self.theme:
            return

        self.theme = name
        self.colours = theme.palette(name)
        self.images.clear()
        self.title_font = tkfont.Font(self, font=theme.HEADING_FONT)
        self.small_font = tkfont.Font(self, font=theme.SMALL_FONT)
        rail = self.colours["rail"]
        self.canvas.configure(background=rail)
        ttk.Style(self).configure(SCROLLBAR, troughcolor=rail, bordercolor=rail)
        self.scrollbar.configure(style=SCROLLBAR)
        self._draw()

    def _draw(self) -> None:
        self.canvas.delete("all")
        self.tops = []
        title = self.title_font.metrics("linespace")
        self.row = max(ROW, title + self.small_font.metrics("linespace"))
        groups: set[str] = set()
        y = TOP

        for item in self.items:
            if item.group and item.group not in groups:
                groups.add(item.group)
                y += GAP if self.tops else 0
                self.canvas.create_text(
                    BADGE_LEFT,
                    y,
                    text=self._fit(item.group, self.title_font, BADGE_LEFT),
                    font=self.title_font,
                    fill=self.colours["muted"],
                    anchor="nw",
                )
                y += title + GAP

            self.tops.append(y)
            y += self.row + GAP

        self.total = y - GAP + TOP
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), self.total))
        self._show_scrollbar()
        self.hover = self._at(self.pointer)

        for bottom in (False, True):
            corner = self._corner(bottom=bottom)
            anchor = "sw" if bottom else "nw"
            self.canvas.create_image(0, 0, image=corner, anchor=anchor, tags=CORNERS[bottom])

        self._place_corners()
        self._paint_all()

    def _paint_all(self) -> None:
        for index in range(len(self.items)):
            self._paint(index)

    def _paint(self, index: int) -> None:
        item, c, tag = self.items[index], self.colours, f"row{index}"
        middle = self.tops[index] + self.row // 2
        opened = item.key == self.selected
        active = opened or index == self.hover
        # The open item stays readable while the rail is locked
        dimmed = self.locked and not opened
        self.canvas.delete(tag)

        if self.focused and not self.by_mouse and item.key == self.cursor:
            outline = self._outline()
            self.canvas.create_image(OUTLINE, middle, image=outline, anchor="w", tags=tag)

        if active:
            marker = self._marker(MARKER_OPEN if opened else MARKER_HOVER)
            # Half of it lies outside, which leaves only the right corners round
            self.canvas.create_image(-MARKER, middle, image=marker, anchor="w", tags=tag)

        if dimmed:
            glyph = c["disabled"]
        elif active:
            glyph = c["accent_text"]
        else:
            glyph = c["add"] if item.add else c["icon_text"]

        centre = BADGE_LEFT + BADGE // 2
        icon = icons.PLUS if item.add else item.icon
        badge = self._badge(icon, glyph, active=active, add=item.add, problem=item.problem)
        self.canvas.create_image(centre, middle, image=badge, tags=tag)

        if not icon:
            self.canvas.create_text(
                centre,
                middle,
                text=initials(item.title),
                font=self.title_font,
                fill=glyph,
                tags=tag,
            )

        text = c["disabled"] if dimmed else c["text"]
        summary = c["error"] if item.problem else c["muted"]
        self.canvas.create_text(
            TEXT_LEFT,
            middle,
            text=self._fit(item.title, self.title_font),
            font=self.title_font,
            fill=text,
            anchor="sw" if item.summary else "w",
            tags=tag,
        )
        self.canvas.create_text(
            TEXT_LEFT,
            middle,
            text=self._fit(item.summary, self.small_font),
            font=self.small_font,
            fill=c["disabled"] if dimmed else summary,
            anchor="nw",
            tags=tag,
        )

        # A row scrolled to the edge passes under the corners
        for corner in CORNERS:
            self.canvas.tag_raise(corner)

    def _badge(
        self, icon: str, glyph: str, *, active: bool, add: bool, problem: bool
    ) -> ImageTk.PhotoImage:
        def draw() -> Image.Image:
            c = self.colours
            side = BADGE + 2 * RING
            radius = BADGE_RADIUS if active else BADGE // 2
            fill = c["add_active" if add else "accent"] if active else c["icon"]
            image = Image.new("RGBA", (side, side), (0, 0, 0, 0))

            if problem:
                image = shapes.rounded(side, side, radius + RING, c["rail"], c["problem"], 2)

            image.alpha_composite(shapes.rounded(BADGE, BADGE, radius, fill), (RING, RING))

            if icon:
                at = (side - GLYPH) // 2
                image.alpha_composite(icons.draw(icon, GLYPH, glyph), (at, at))

            return image

        return self._photo(("badge", icon, glyph, active, add, problem), draw)

    def _marker(self, height: int) -> ImageTk.PhotoImage:
        colour = self.colours["marker"]
        return self._photo(
            ("marker", height), lambda: shapes.rounded(2 * MARKER, height, MARKER, colour)
        )

    def _outline(self) -> ImageTk.PhotoImage:
        width = max(self.canvas.winfo_width() - 2 * OUTLINE, 1)
        height = self.row + GAP + 2
        c = self.colours
        return self._photo(
            ("outline", width),
            lambda: shapes.rounded(width, height, theme.RADIUS, c["rail"], c["accent"], 2),
        )

    # Only what lies outside the curve is painted, a row under it stays visible
    def _corner(self, *, bottom: bool) -> ImageTk.PhotoImage:
        def draw() -> Image.Image:
            side = 2 * RADIUS
            top = RADIUS if bottom else 0
            inside = shapes.rounded(side, side, RADIUS, self.colours["rail"])
            image = Image.new("RGBA", (side, side), self.colours["background"])
            image.putalpha(ImageChops.invert(inside.getchannel("A")))
            return image.crop((0, top, RADIUS, top + RADIUS))

        return self._photo(("corner", bottom), draw)

    def _place_corners(self) -> None:
        for corner, y in zip(CORNERS, (0, self.canvas.winfo_height()), strict=True):
            self.canvas.coords(corner, 0, self.canvas.canvasy(y))

    # Tk shows nothing once Python drops the image, so each one is kept
    def _photo(
        self, key: tuple[object, ...], draw: Callable[[], Image.Image]
    ) -> ImageTk.PhotoImage:
        if key not in self.images:
            self.images[key] = ImageTk.PhotoImage(draw(), master=self)

        return self.images[key]

    def _fit(self, text: str, font: tkfont.Font, left: int = TEXT_LEFT) -> str:
        return shorten(text, font, self.canvas.winfo_width() - left - TEXT_RIGHT)

    def _tip_text(self) -> str:
        if self.hover is None:
            return ""

        item = self.items[self.hover]
        whole = (
            self._fit(item.title, self.title_font) == item.title
            and self._fit(item.summary, self.small_font) == item.summary
        )
        return "" if whole else f"{item.title}\n{item.summary}".strip()

    def _key(self, action: Callable[[], None]) -> str:
        self.by_mouse = False
        action()
        self._paint_all()
        return "break"

    def _move(self, step: int) -> None:
        keys = [item.key for item in self.items]

        if not keys:
            return

        index = keys.index(self.cursor) + step if self.cursor in keys else 0
        index = max(0, min(index, len(keys) - 1))
        self.cursor = keys[index]
        self._reveal(index)

    # Marked first, so the callback may put the old item back with select()
    def _open(self) -> None:
        if self.locked or self.cursor is None:
            return

        key = self.cursor
        self.select(key)
        self.on_select(key)

    def _focus(self, *, focused: bool) -> None:
        self.focused = focused

        if not focused:
            self.by_mouse = False
        elif self.cursor is None and self.items:
            self.cursor = self.selected or self.items[0].key

        self._paint_all()

    def _press(self, y: int) -> None:
        self.by_mouse = True
        self.pressed = None if self.locked else self._at(y)
        self.canvas.focus_set()

    def _release(self, event: "tk.Event[tk.Canvas]") -> None:
        pressed, self.pressed = self.pressed, None
        inside = 0 <= event.x < self.canvas.winfo_width()

        # A press dragged off the row is no click
        if pressed is not None and inside and self._at(event.y) == pressed:
            self.cursor = self.items[pressed].key
            self._open()

    def _at(self, y: int | None) -> int | None:
        if y is None or not 0 <= y < self.canvas.winfo_height():
            return None

        at = self.canvas.canvasy(y)
        return next((i for i, top in enumerate(self.tops) if top <= at < top + self.row), None)

    def _leave(self) -> None:
        self.pointer = None
        self._track()

    # Without a position it looks again under the last one, the rows may have moved
    def _track(self, y: int | None = None) -> None:
        self.pointer = self.pointer if y is None else y
        old, self.hover = self.hover, None if self.locked else self._at(self.pointer)

        if old == self.hover:
            return

        for index in (old, self.hover):
            if index is not None:
                self._paint(index)

        self.tip.hide()

        if self.hover is not None:
            self.tip.schedule()

    def _scroll(self, step: int) -> None:
        if self.total > self.canvas.winfo_height():
            self.canvas.yview_scroll(step, "units")
            self._moved()

    def _scroll_to(self, *args: str) -> None:
        self.tk.call(self.canvas, "yview", *args)
        self._moved()

    def _reveal(self, index: int) -> None:
        top = self.tops[index] - GAP if index else 0
        bottom = self.tops[index] + self.row + GAP
        view, visible = self.canvas.winfo_height(), self.canvas.canvasy(0)

        if top < visible:
            self.canvas.yview_moveto(top / self.total)
        elif bottom > visible + view:
            self.canvas.yview_moveto((bottom - view) / self.total)

        self._moved()

    # The corners stay with the window while the rows scroll
    def _moved(self) -> None:
        self._place_corners()
        self._track()

    def _resize(self, width: int, height: int) -> None:
        first = self.seen == (0, 0)
        wider = width != self.seen[0]
        self.seen = (width, height)

        if wider:
            self._draw()
        else:
            self._show_scrollbar()
            self._moved()

        # An item opened before the rail had a size could not be scrolled to
        if first and self.cursor is not None:
            self._reveal([item.key for item in self.items].index(self.cursor))

    def _show_scrollbar(self) -> None:
        if self.total <= self.canvas.winfo_height():
            self.scrollbar.pack_forget()
        elif not self.scrollbar.winfo_manager():
            self.scrollbar.pack(side="right", fill="y", before=self.canvas)
