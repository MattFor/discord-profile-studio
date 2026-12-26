import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.gui.motion import Motion, between

# Tk 8.6 on X11 reports the wheel as buttons 4 and 5 instead of <MouseWheel>
X11_WHEEL_EVENTS = ("<Button-4>", "<Button-5>")
# A wheel step moves by this part of what is in view, like Tk's own
STEP = 0.1
SCROLL_MS = 180
# How far below its place a new page starts
RISE = 18


# Takes a canvas to where it is sent in one sweep, wheel steps that come meanwhile add up
class Glide:
    def __init__(self, canvas: tk.Canvas, moved: Callable[[], None] | None = None) -> None:
        self.canvas = canvas
        self.moved = moved
        self.motion = Motion(canvas)
        self.goal = 0.0

    def by(self, distance: float) -> None:
        start = self.goal if self.motion.running else self.canvas.canvasy(0)
        self.to(start + distance)

    def to(self, top: float) -> None:
        start = self.canvas.canvasy(0)
        self.goal = goal = max(0, min(top, self._height() - self.canvas.winfo_height()))
        self.motion.run(lambda part: self._show(between(start, goal, part)), SCROLL_MS)

    # The scrollbar and a new page put the view somewhere themselves
    def jump(self, *args: str | float) -> None:
        self.motion.stop()
        self.canvas.tk.call(self.canvas, "yview", *args)
        self._show_moved()

    def _show(self, top: float) -> None:
        self.canvas.yview_moveto(top / max(self._height(), 1))
        self._show_moved()

    def _show_moved(self) -> None:
        if self.moved is not None:
            self.moved()

    def _height(self) -> float:
        region = self.canvas.tk.splitlist(self.canvas.cget("scrollregion"))
        return float(region[3]) if region else 0


class ScrollableFrame(ttk.Frame):
    scrollbar: ttk.Scrollbar
    window: int

    # surface names the styles to use, e.g. "Panel"
    def __init__(self, master: tk.Misc, *, surface: str = "") -> None:
        self.prefix = f"{surface}." if surface else ""
        super().__init__(master, style=f"{self.prefix}TFrame")
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.inner = ttk.Frame(self.canvas, style=f"{self.prefix}TFrame")
        self.wheel_bound = False
        self.glide = Glide(self.canvas)
        self.settling = Motion(self.canvas)

    def build(self) -> None:
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.glide.jump)

        self.canvas.configure(yscrollcommand=self._scrolled)
        self.recolour()
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", lambda _: self._fit_region())
        self.canvas.bind(
            "<Configure>", lambda event: self.canvas.itemconfigure(self.window, width=event.width)
        )

        # Wheel only scrolls this frame while the pointer is over it
        self.bind("<Enter>", lambda _: self._bind_wheel())
        self.bind("<Leave>", lambda _: self._unbind_wheel())
        self.bind("<Destroy>", lambda _: self._unbind_wheel(), add="+")

    # The canvas is a plain tk widget, theme.apply recolours it by hand
    def recolour(self) -> None:
        surface = ttk.Style(self).lookup(f"{self.prefix}TFrame", "background")
        self.canvas.configure(background=surface)

    # Another page is in the frame, which shows from its top
    def turn(self) -> None:
        self.glide.jump("moveto", 0)
        self.settle()

    # What is in the frame rises into its place
    def settle(self) -> None:
        self.settling.run(
            lambda part: self.canvas.coords(self.window, 0, round(between(RISE, 0, part)))
        )

    # Scrolls just enough to bring a widget inside inner into view, e.g. on keyboard focus
    def reveal(self, widget: tk.Misc) -> None:
        self.update_idletasks()
        top = widget.winfo_rooty() - self.inner.winfo_rooty()
        bottom = top + widget.winfo_height()
        total = self.inner.winfo_height()
        view = self.canvas.winfo_height()
        visible = self.canvas.canvasy(0)

        if not total:
            return

        if top < visible:
            self.glide.to(top)
        elif bottom > visible + view:
            self.glide.to(bottom - view)

    def _x11(self) -> bool:
        return str(self.tk.call("tk", "windowingsystem")) == "x11"

    def _bind_wheel(self) -> None:
        self.bind_all("<MouseWheel>", self._wheel)

        if self._x11():
            self.bind_all("<Button-4>", lambda _: self._scroll(-1))
            self.bind_all("<Button-5>", lambda _: self._scroll(1))

        self.wheel_bound = True

    # Only its own binding, so a frame destroyed under the pointer leaves no dead handler
    def _unbind_wheel(self) -> None:
        if not self.wheel_bound:
            return

        self.unbind_all("<MouseWheel>")

        if self._x11():
            for name in X11_WHEEL_EVENTS:
                self.unbind_all(name)

        self.wheel_bound = False

    # Hidden by colour, not unpacked, so the content never reflows when it starts to fit
    def _scrolled(self, first: float | str, last: float | str) -> None:
        self.scrollbar.set(first, last)
        idle = float(first) <= 0 and float(last) >= 1
        kind = "Idle.Vertical.TScrollbar" if idle else "Vertical.TScrollbar"
        self.scrollbar.configure(style=f"{self.prefix}{kind}")

    def _fit_region(self) -> None:
        # Not the bounding box, which a page that still rises would stretch
        region = (0, 0, self.inner.winfo_width(), self.inner.winfo_height())
        self.canvas.configure(scrollregion=region)

    def _scroll(self, step: int) -> None:
        # Nothing to scroll while everything fits
        if self.canvas.yview() == (0.0, 1.0):
            return

        self.glide.by(step * STEP * self.canvas.winfo_height())

    def _wheel(self, event: "tk.Event[tk.Misc]") -> None:
        if event.delta:
            self._scroll(-1 if event.delta > 0 else 1)
