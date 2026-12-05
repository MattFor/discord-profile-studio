import tkinter as tk
from tkinter import ttk

# Tk 8.6 on X11 reports the wheel as buttons 4 and 5 instead of <MouseWheel>
WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")
WHEEL_UP_BUTTON = 4


class ScrollableFrame(ttk.Frame):
    scrollbar: ttk.Scrollbar

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.inner = ttk.Frame(self.canvas)
        self.wheel_bound = False

    def build(self) -> None:
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)

        self.canvas.configure(yscrollcommand=self._scrolled)
        self.recolour()
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", lambda _: self._fit_region())
        self.canvas.bind(
            "<Configure>", lambda event: self.canvas.itemconfigure(window, width=event.width)
        )

        # Wheel only scrolls this frame while the pointer is over it
        self.bind("<Enter>", lambda _: self._bind_wheel())
        self.bind("<Leave>", lambda _: self._unbind_wheel())
        self.bind("<Destroy>", lambda _: self._unbind_wheel(), add="+")
        # The canvas is a plain tk widget, it follows a theme switch by hand
        self.bind("<<ThemeChanged>>", lambda _: self.recolour(), add="+")

    def recolour(self) -> None:
        self.canvas.configure(background=ttk.Style(self).lookup("TFrame", "background"))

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
            self.canvas.yview_moveto(top / total)
        elif bottom > visible + view:
            self.canvas.yview_moveto((bottom - view) / total)

    def _bind_wheel(self) -> None:
        for name in WHEEL_EVENTS:
            self.bind_all(name, self._wheel)

        self.wheel_bound = True

    # Only its own binding, so a frame destroyed under the pointer leaves no dead handler
    def _unbind_wheel(self) -> None:
        if not self.wheel_bound:
            return

        for name in WHEEL_EVENTS:
            self.unbind_all(name)

        self.wheel_bound = False

    # Hidden by colour, not unpacked, so the content never reflows when it starts to fit
    def _scrolled(self, first: float | str, last: float | str) -> None:
        self.scrollbar.set(first, last)
        idle = float(first) <= 0 and float(last) >= 1
        self.scrollbar.configure(
            style="Idle.Vertical.TScrollbar" if idle else "Vertical.TScrollbar"
        )

    def _fit_region(self) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _wheel(self, event: "tk.Event[tk.Misc]") -> None:
        # Nothing to scroll while everything fits
        if self.canvas.yview() == (0.0, 1.0):
            return

        up = event.num == WHEEL_UP_BUTTON or event.delta > 0

        self.canvas.yview_scroll(-1 if up else 1, "units")
