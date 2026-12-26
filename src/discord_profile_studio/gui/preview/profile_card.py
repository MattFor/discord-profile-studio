import tkinter as tk

from PIL import Image, ImageTk

from discord_profile_studio.core.color import to_int
from discord_profile_studio.core.exceptions import ValidationError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.motion import blend
from discord_profile_studio.gui.preview.images import TOP, ImageStore, mask
from discord_profile_studio.gui.preview.renderer import CARD, MUTED, TEXT, TILE, Ink, Renderer
from discord_profile_studio.gui.preview.widget_card import HEADING, PADDING, RADIUS, WIDTH
from discord_profile_studio.models.profile import Profile
from discord_profile_studio.storage import pictures

BANNER = 105
AVATAR = 80
# The gap that the card leaves around the avatar
RING = 6
NAME_INK = Ink(TEXT, HEADING)
LINE_INK = Ink(TEXT, "TkDefaultFont")
MUTED_INK = Ink(MUTED, "TkDefaultFont")
PLACEHOLDER = tr("Display name")
ABOUT_LINES = 8
STATUS_LINES = 2
# Without a banner Discord takes a colour from the avatar
PLAIN = "#5865F2"
# How much of its own card colour Discord lays over the two colours of a theme
VEIL = 0.6


def _colour(value: str) -> str:
    try:
        return f"#{to_int(value):06x}"
    except ValidationError:
        return ""


# The top of a profile, over the presence and the widgets
class ProfileCard:
    def __init__(self, canvas: tk.Canvas, images: ImageStore) -> None:
        self.canvas: tk.Canvas = canvas
        self.images: ImageStore = images
        self.tag: str = "profile-card"
        self.renderer: Renderer = Renderer(canvas, self.tag)
        # Tk drops an image as soon as Python lets go of it
        self.plain: ImageTk.PhotoImage | None = None
        self.drawn: str = ""
        self.themed: ImageTk.PhotoImage | None = None

    def clear(self) -> None:
        self.renderer.clear()

    def draw(self, profile: Profile, x: int, y: int) -> int:
        paint = self.renderer
        background = paint.card((x, y, x + WIDTH, y), RADIUS)
        left, width = x + PADDING, WIDTH - 2 * PADDING
        self._banner(profile, x, y)

        first, second = _colour(profile.primary_color), _colour(profile.accent_color)
        ends = (self._veiled(first), self._veiled(second)) if first and second else None
        top = y + BANNER - AVATAR // 2
        ring = (left - RING, top - RING, left + AVATAR + RING, top + AVATAR + RING)
        # Of a theme, the colour it has at the height of the avatar, near enough to its start
        paint.disc(ring, blend(*ends, 0.35) if ends else CARD)
        paint.disc((left, top, left + AVATAR, top + AVATAR), TILE)

        if picture := self._picture(profile.avatar, AVATAR, AVATAR):
            paint.image((left, top), picture)

        bottom = max(self._status(profile.status, x, y + BANNER), top + AVATAR) + 10
        name = profile.display_name.strip()
        ink = NAME_INK if name else Ink(MUTED, NAME_INK.font)
        bottom = paint.text((left, bottom), name or PLACEHOLDER, ink, width)

        if pronouns := profile.pronouns.strip():
            bottom = paint.text((left, bottom + 2), pronouns, MUTED_INK, width)

        # The line breaks stay, as on Discord
        lines = [
            line
            for text in profile.about.strip().splitlines()
            for line in paint.fit(text, LINE_INK.font, width, ABOUT_LINES)
        ]

        for index, line in enumerate(lines[:ABOUT_LINES]):
            bottom = paint.text((left, bottom + (0 if index else 10)), line, LINE_INK, width)

        height = bottom + PADDING - y
        paint.reshape(background, (x, y, x + WIDTH, y + height), RADIUS)

        if ends:
            self.themed = ImageTk.PhotoImage(_gradient(*ends, height), master=self.canvas)
            item = self.canvas.create_image(x, y, image=self.themed, anchor="nw", tags=self.tag)
            self.canvas.tag_lower(item, self.tag)
            self.canvas.tag_lower(background, item)

        return height

    def _veiled(self, colour: str) -> str:
        return blend(colour, self.renderer.colour(CARD), VEIL)

    def _banner(self, profile: Profile, x: int, y: int) -> None:
        if picture := self._picture(profile.banner, (WIDTH, BANNER), TOP):
            self.renderer.image((x, y), picture)
            return

        colour = _colour(profile.banner_color) or _colour(profile.primary_color) or PLAIN

        if self.plain is None or colour != self.drawn:
            self.plain = ImageTk.PhotoImage(_top(colour), master=self.canvas)
            self.drawn = colour

        self.renderer.image((x, y), self.plain)

    # In the bubble beside the avatar
    def _status(self, status: str, x: int, y: int) -> int:
        text = status.strip()

        if not text:
            return y

        paint = self.renderer
        left = x + PADDING + AVATAR + 2 * RING
        width = x + WIDTH - PADDING - left - 20
        lines = paint.fit(text, LINE_INK.font, width, STATUS_LINES)
        widest = max(paint.measure(line, LINE_INK.font) for line in lines)
        height = len(lines) * paint.linespace(LINE_INK.font)
        paint.box((left, y + 8, left + widest + 20, y + 8 + height + 12), TILE, 10)
        paint.text((left + 10, y + 14), text, LINE_INK, width, STATUS_LINES)
        return y + height + 20

    def _picture(
        self, name: str, size: int | tuple[int, int], radius: int
    ) -> ImageTk.PhotoImage | None:
        path = pictures.find(name)
        return None if path is None else self.images.rounded(path, size, radius)


def _gradient(first: str, second: str, height: int) -> Image.Image:
    size = (WIDTH, height)
    image = Image.composite(
        Image.new("RGBA", size, second),
        Image.new("RGBA", size, first),
        Image.linear_gradient("L").resize(size),
    )
    image.putalpha(mask(size, RADIUS))
    return image


def _top(colour: str) -> Image.Image:
    image = Image.new("RGBA", (WIDTH, BANNER), colour)
    image.putalpha(mask((WIDTH, BANNER), TOP))
    return image
