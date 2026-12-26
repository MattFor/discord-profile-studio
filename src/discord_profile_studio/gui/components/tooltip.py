import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.gui.motion import QUICK_MS, Motion

OFFSET = 6
WRAP = 320
MARGIN = 4


class Tooltip:
    def __init__(
        self,
        widget: tk.Misc,
        text: str | Callable[[], str],
        delay_ms: int = 500,
        wrap: int = WRAP,
    ) -> None:
        self.widget = widget
        # A callable is read each time, so the tip can follow text that changes
        self.text: str | Callable[[], str] = text
        self.delay_ms = delay_ms
        # 0 keeps each line whole
        self.wrap = wrap
        self.window: tk.Toplevel | None = None
        self.pending: str | None = None
        self.motion = Motion(widget)

        widget.bind("<Enter>", lambda _: self.schedule(), add="+")
        for sequence in ("<Leave>", "<ButtonPress>", "<KeyPress>", "<Destroy>", "<Unmap>"):
            widget.bind(sequence, lambda _: self.hide(), add="+")

    def current_text(self) -> str:
        return self.text() if callable(self.text) else self.text

    def schedule(self) -> None:
        self.cancel()
        self.pending = self.widget.after(self.delay_ms, self.show)

    def cancel(self) -> None:
        if self.pending is not None:
            self.widget.after_cancel(self.pending)
            self.pending = None

    def show(self) -> None:
        self.pending = None
        text = self.current_text()

        if not text or self.window is not None or not self.widget.winfo_viewable():
            return

        window = tk.Toplevel(self.widget)
        window.withdraw()
        system = str(window.tk.call("tk", "windowingsystem"))

        # Each platform's own kind of help window: no title bar, no taskbar entry, no focus
        if system == "aqua":
            window.tk.call(
                "::tk::unsupported::MacWindowStyle", "style", str(window), "help", "none"
            )
        else:
            window.wm_overrideredirect(boolean=True)

            if system == "x11":
                window.wm_attributes("-type", "tooltip")

        frame = ttk.Frame(window, style="Tooltip.TFrame", padding=(8, 4))
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame, text=text, style="Tooltip.TLabel", wraplength=self.wrap, justify="left"
        ).pack()

        window.update_idletasks()
        window.geometry("+{}+{}".format(*self._position(window)))
        window.wm_attributes("-alpha", 0)
        window.deiconify()
        self.window = window
        self.motion.run(lambda part: window.wm_attributes("-alpha", part), QUICK_MS)

    def hide(self) -> None:
        self.cancel()
        self.motion.stop()

        if self.window is not None:
            self.window.destroy()
            self.window = None

    # Below the widget, kept on the screen
    def _position(self, window: tk.Toplevel) -> tuple[int, int]:
        widget = self.widget
        x = widget.winfo_pointerx() if widget.winfo_width() > WRAP else widget.winfo_rootx()
        y = widget.winfo_rooty() + widget.winfo_height() + OFFSET
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()

        if y + height > widget.winfo_screenheight() - MARGIN:
            y = widget.winfo_rooty() - height - OFFSET

        x = max(MARGIN, min(x, widget.winfo_screenwidth() - width - MARGIN))
        return x, max(MARGIN, y)
