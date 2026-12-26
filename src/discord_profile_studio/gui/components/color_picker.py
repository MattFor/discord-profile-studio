import colorsys
import re
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from PIL import Image, ImageChops, ImageTk

from discord_profile_studio.gui import theme

WIDTH = 300
FIELD_HEIGHT = 150
HUE_HEIGHT = 16
MARK = 6
STEP = 0.02
HEX = re.compile(r"#?([0-9a-fA-F]{6})")


# One hue with its saturation to the right and its brightness upwards, all hues in a strip below,
# and the colour as text. The value changes once a drag or a key ends, not on the way
class ColorPicker(ttk.Frame):
    field: tk.Canvas
    strip: tk.Canvas
    swatch: tk.Frame
    entry: ttk.Entry

    def __init__(self, master: tk.Misc, initial: str = "#5865F2") -> None:
        super().__init__(master)
        self.value = tk.StringVar(value=initial)
        self.text = tk.StringVar(value=initial)
        self.parts = _parts(initial)
        self.showing = False

    def build(self) -> None:
        self.shades = ImageTk.PhotoImage("RGB", (WIDTH, FIELD_HEIGHT), master=self)
        self.hues = ImageTk.PhotoImage(_hues(WIDTH, HUE_HEIGHT), master=self)
        self.field = self._canvas(self.shades, FIELD_HEIGHT, self._pick)
        self.strip = self._canvas(self.hues, HUE_HEIGHT, self._pick_hue)
        self.strip.pack_configure(pady=(10, 12))

        for key, dx, dy in (
            ("Left", -1, 0),
            ("Right", 1, 0),
            ("Up", 0, 1),
            ("Down", 0, -1),
        ):
            self.field.bind(f"<{key}>", lambda _, dx=dx, dy=dy: self._move(0, dx, dy))
            self.strip.bind(f"<{key}>", lambda _, turn=dx + dy: self._move(turn, 0, 0))

        row = ttk.Frame(self)
        row.pack(fill="x")
        self.swatch = tk.Frame(row, width=44, height=30)
        self.swatch.pack(side="left", padx=(0, 10))
        self.entry = ttk.Entry(row, textvariable=self.text, width=10)
        self.entry.pack(side="left")

        self.text.trace_add("write", lambda *_: self._typed())
        self.value.trace_add("write", lambda *_: self._follow())
        self._show()

    def _canvas(
        self, image: ImageTk.PhotoImage, height: int, pick: Callable[[float, float], None]
    ) -> tk.Canvas:
        c = theme.colours(self)
        canvas = tk.Canvas(
            self,
            width=WIDTH,
            height=height,
            takefocus=1,
            borderwidth=0,
            highlightthickness=2,
            highlightbackground=c["border"],
            highlightcolor=c["text"],
        )
        canvas.pack()
        # The ring for the focus is part of the canvas
        canvas.create_image(2, 2, image=image, anchor="nw")

        def at(event: "tk.Event[tk.Misc]") -> None:
            canvas.focus_set()
            pick(_share(event.x - 2, WIDTH), _share(event.y - 2, height))
            self._show()

        canvas.bind("<Button-1>", at)
        canvas.bind("<B1-Motion>", at)
        canvas.bind("<ButtonRelease-1>", lambda _: self._use())
        canvas.bind("<KeyRelease>", lambda _: self._use())
        return canvas

    def _pick(self, x: float, y: float) -> None:
        self.parts = self.parts[0], x, 1 - y

    def _pick_hue(self, x: float, _: float) -> None:
        self.parts = x, *self.parts[1:]

    def _move(self, turn: int, dx: int, dy: int) -> None:
        moved = zip(self.parts, (turn, dx, dy), strict=True)
        hue, saturation, brightness = (min(max(at + by * STEP, 0), 1) for at, by in moved)
        self.parts = hue, saturation, brightness
        self._show()

    # A colour set from outside
    def _follow(self) -> None:
        colour = self.value.get()

        if colour.upper() != _hex(self.parts) and HEX.fullmatch(colour):
            self._take(colour)
            self._show()

    def _typed(self) -> None:
        if self.showing:
            return

        text = self.text.get().strip()
        found = HEX.fullmatch(text)
        self.entry.state(["!invalid" if found else "invalid"])

        if found:
            self._take(text)
            self._show(text=False)
            self._use()

    # One without a hue, like white, keeps the hue that shows
    def _take(self, colour: str) -> None:
        hue, saturation, brightness = _parts(colour)
        self.parts = hue if saturation else self.parts[0], saturation, brightness

    def _use(self) -> None:
        if self.value.get().upper() != _hex(self.parts):
            self.value.set(_hex(self.parts))

    def _show(self, *, text: bool = True) -> None:
        hue, saturation, brightness = self.parts
        self.shades.paste(_shades(hue, WIDTH, FIELD_HEIGHT))
        self.swatch.configure(background=_hex(self.parts))
        x, y = 2 + saturation * (WIDTH - 1), 2 + (1 - brightness) * (FIELD_HEIGHT - 1)
        at = 2 + hue * (WIDTH - 1)

        # Light on dark, so a mark shows on any colour
        for canvas, box in (
            (self.field, (x - MARK, y - MARK, x + MARK, y + MARK)),
            (self.strip, (at - 3, 1, at + 3, HUE_HEIGHT + 2)),
        ):
            canvas.delete("mark")
            make = canvas.create_oval if canvas is self.field else canvas.create_rectangle
            make(*box, outline="#000000", width=4, tags="mark")
            make(*box, outline="#ffffff", width=2, tags="mark")

        if text:
            self.showing = True
            self.text.set(_hex(self.parts))
            self.entry.state(["!invalid"])
            self.showing = False


def _share(at: int, size: int) -> float:
    return min(max(at / (size - 1), 0), 1)


def _parts(colour: str) -> tuple[float, float, float]:
    found = HEX.fullmatch(colour)
    red, green, blue = bytes.fromhex(found[1] if found else "000000")
    return colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)


def _hex(parts: tuple[float, float, float]) -> str:
    return "#" + bytes(round(255 * part) for part in colorsys.hsv_to_rgb(*parts)).hex().upper()


def _hues(width: int, height: int) -> Image.Image:
    turn = Image.linear_gradient("L").transpose(Image.Transpose.ROTATE_90)
    full = Image.new("L", turn.size, 255)
    return Image.merge("HSV", (turn, full, full)).convert("RGB").resize((width, height))


def _shades(hue: float, width: int, height: int) -> Image.Image:
    down = Image.linear_gradient("L")
    across = down.transpose(Image.Transpose.ROTATE_90)
    up = down.transpose(Image.Transpose.ROTATE_180)
    pure = Image.new("RGB", down.size, _hex((hue, 1, 1)))
    tinted = Image.composite(pure, Image.new("RGB", down.size, "#ffffff"), across)
    return ImageChops.multiply(tinted, up.convert("RGB")).resize((width, height))
