import tkinter as tk
from decimal import Decimal
from itertools import count
from urllib.parse import urlsplit

from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.gui.preview.renderer import (
    ERROR,
    MUTED,
    TEXT,
    TILE,
    Ink,
    Renderer,
)
from discord_profile_studio.models.widget import FieldType, Widget, WidgetField
from discord_profile_studio.widgets.spec import number, problem

HEADING = "TkHeadingFont"
BODY = "TkDefaultFont"
CAPTION = "TkSmallCaptionFont"

TITLE_INK = Ink(TEXT, HEADING)
LABEL_INK = Ink(MUTED, CAPTION)
VALUE_INK = Ink(TEXT, BODY)
NOTE_INK = Ink(ERROR, CAPTION)
HOST_INK = Ink(TEXT, CAPTION)
STATE_INK = Ink(MUTED, CAPTION)

WIDTH = 300
PADDING = 12
ROW_GAP = 10
LABEL_GAP = 2
TILE_HEIGHT = 48
TILE_GAP = 10
RADIUS = 8
# Lines a text value may take before it is cut with an ellipsis
TEXT_LINES = 3
NOTE_LINES = 2
LOADING = "Loading"
FAILED = "Could not load"

# JavaScript writes numbers out in full only between these powers of ten
_PLAIN = range(-6, 21)

_ids = count()


# Discord's client is JavaScript, so a number shows as the double it parses, written the JS way
def shown_number(value: float) -> str:
    if value == 0:
        return "0"

    digits = Decimal(repr(float(value)))

    if digits.adjusted() in _PLAIN:
        return format(digits.normalize(), "f")

    mantissa, exponent = f"{digits.normalize():e}".split("e")

    return f"{mantissa}e{'+' if int(exponent) > 0 else '-'}{abs(int(exponent))}"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or url
    except ValueError:
        return url


class WidgetCard:
    def __init__(self, canvas: tk.Canvas, images: ImageStore) -> None:
        self.canvas: tk.Canvas = canvas
        self.images: ImageStore = images
        self.tag: str = f"widget-card-{next(_ids)}"
        self.renderer: Renderer = Renderer(canvas, self.tag)

    def draw(self, widget: Widget, x: int, y: int) -> int:
        paint = self.renderer
        background = paint.card((x, y, x + WIDTH, y), RADIUS)
        left = x + PADDING
        width = WIDTH - 2 * PADDING
        title = widget.name or f"Widget ({widget.application_id})"
        top = paint.text((left, y + PADDING), title, TITLE_INK, width)

        for field in widget.fields:
            top = paint.text((left, top + ROW_GAP), field.name, LABEL_INK, width)
            top = self._value(field, left, top + LABEL_GAP, width)

        bottom = top + PADDING
        paint.reshape(background, (x, y, x + WIDTH, bottom), RADIUS)

        return bottom - y

    def clear(self) -> None:
        self.renderer.clear()

    def outline(self, *, shown: bool) -> None:
        self.renderer.outline(shown=shown)

    # A value as Discord would show it, then the editor's words for what is wrong with it
    def _value(self, field: WidgetField, left: int, top: int, width: int) -> int:
        paint = self.renderer
        issue = problem(field.kind, field.value)
        value = field.value.strip()
        parsed = number(value) if field.kind is FieldType.NUMBER else None

        if field.kind is FieldType.IMAGE and issue is None:
            top = self._image(value, left, top, width)
        elif parsed is not None:
            top = paint.text((left, top), shown_number(parsed), VALUE_INK, width)
        elif value:
            lines = TEXT_LINES if field.kind is FieldType.TEXT else 1
            top = paint.text((left, top), value, VALUE_INK, width, lines)

        if issue is not None:
            top = paint.text((left, top), _sentence(issue), NOTE_INK, width, NOTE_LINES)

        return top

    def _image(self, url: str, left: int, top: int, width: int) -> int:
        paint = self.renderer
        image = self.images.rounded(url, TILE_HEIGHT, RADIUS)

        if image is not None:
            paint.image((left, top), image)
            return top + TILE_HEIGHT

        # Same size as the image, so nothing below moves once it arrives
        paint.box((left, top, left + TILE_HEIGHT, top + TILE_HEIGHT), TILE, RADIUS)
        failed = self.images.has_failed(url, TILE_HEIGHT, RADIUS)
        beside = left + TILE_HEIGHT + TILE_GAP
        room = width - TILE_HEIGHT - TILE_GAP
        middle = top + (TILE_HEIGHT - 2 * paint.linespace(CAPTION)) // 2
        below = paint.text((beside, middle), _host(url), HOST_INK, room)
        paint.text((beside, below), FAILED if failed else LOADING, STATE_INK, room)

        return top + TILE_HEIGHT
