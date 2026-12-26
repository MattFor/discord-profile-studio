import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from PIL import Image, ImageTk

from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.components.rail import CUT, Rail
from discord_profile_studio.gui.components.scrollable import ScrollableFrame


# One plate: the rail cuts off its left corners, the form its right ones
class RailForm(ttk.Frame):
    rail: Rail
    scroll: ScrollableFrame
    corners: list[ImageTk.PhotoImage]

    def __init__(self, master: tk.Misc, on_select: Callable[[str], None]) -> None:
        super().__init__(master)
        self.on_select = on_select
        self.theme = ""

    def build(self) -> None:
        self.rail = Rail(self, self.on_select)
        self.rail.build()
        self.rail.pack(side="left", fill="y")
        self.scroll = ScrollableFrame(self, surface="Panel")
        self.scroll.build()
        # Ends above and below the corners, which would cover its thumb
        self.scroll.scrollbar.pack_configure(pady=CUT)
        self.scroll.pack(side="left", fill="both", expand=True)
        self.corners = []

        # Placed by its edges, so resizing moves the corners without drawing them again
        for rely in (0, 1):
            image = ImageTk.PhotoImage("RGB", (CUT, CUT), master=self)
            corner = tk.Label(self.scroll, image=image, borderwidth=0, highlightthickness=0)
            anchor = "se" if rely else "ne"
            corner.place(relx=1, rely=rely, anchor=anchor, width=CUT, height=CUT)
            self.corners.append(image)

        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        # Aqua sends no theme event to a hidden tab
        self.bind("<Map>", lambda _: self._recolour())
        self._recolour()

    def _recolour(self) -> None:
        name = theme.current(self)

        # Any change to any style sends the event
        if name == self.theme:
            return

        self.theme = name
        colours = theme.palette(name)
        side = 2 * CUT
        sheet = Image.new("RGBA", (side, side), colours["background"])
        sheet.alpha_composite(shapes.plate(side, side, CUT, colours["panel"]))

        for image, top in zip(self.corners, (0, CUT), strict=True):
            image.paste(sheet.crop((CUT, top, side, top + CUT)).convert("RGB"))
