import tkinter as tk
from itertools import count
from urllib.parse import urlsplit

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.preview.images import FADE, FADED, ImageStore, Size
from discord_profile_studio.gui.preview.renderer import (
    ERROR,
    MUTED,
    TEXT,
    TILE,
    Box,
    Ink,
    Point,
    Renderer,
)
from discord_profile_studio.models.widget import FieldType, Slot, Surface, Widget, WidgetField
from discord_profile_studio.widgets.display import Content, content, shown
from discord_profile_studio.widgets.spec import milliseconds, number, problem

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
LOADING = tr("Loading")
FAILED = tr("Could not load")

# Discord's names of the two halves of the widget on a profile
TOP = "widget_top"
BOTTOM = "widget_bottom"
# The other places that show values of the widget, drawn small below it
ASIDES = {
    "mini_profile": tr("Mini profile"),
    "activity_accessory": tr("While playing"),
    "add_widget_preview": tr("In the list of widgets to add"),
}
APP_ICON = 16
ICON = 14
ICON_GAP = 4
PICTURE = 84
SMALL_PICTURE = 40
# The large picture fills the right end of the top, in the proportions of a profile
HERO = (140, 130)
COLUMNS = 3
BAR_HEIGHT = 6

_ids = count()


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
        # Of the widget being drawn
        self.application_id: str = ""
        self.fields: dict[str, WidgetField] = {}

    def draw(self, widget: Widget, x: int, y: int) -> int:
        paint = self.renderer
        background = paint.card((x, y, x + WIDTH, y), RADIUS)
        self.application_id = widget.application_id
        self.fields = {field.name: field for field in widget.fields}
        parts = {key: part for key, part in widget.surfaces.items() if part.slots}

        bottom = self._designed(widget, parts, x, y) if parts else self._listed(widget, x, y)
        paint.reshape(background, (x, y, x + WIDTH, bottom), RADIUS)

        return bottom - y

    def clear(self) -> None:
        self.renderer.clear()

    def outline(self, *, shown: bool) -> None:
        self.renderer.outline(shown=shown)

    # The layout is not known yet, so each field stands in a list under its own name
    def _listed(self, widget: Widget, x: int, y: int) -> int:
        paint = self.renderer
        left = x + PADDING
        width = WIDTH - 2 * PADDING
        title = widget.name or tr("Widget ({application})", application=widget.application_id)
        top = paint.text((left, y + PADDING), title, TITLE_INK, width)

        for field in widget.fields:
            top = paint.text((left, top + ROW_GAP), field.name, LABEL_INK, width)
            top = self._value(field, left, top + LABEL_GAP, width)

        return top + PADDING

    # The widget as a profile shows it, then the values that only show in other places
    def _designed(self, widget: Widget, parts: dict[str, Surface], x: int, y: int) -> int:
        bottom = self._top(widget, parts.get(TOP, Surface()), x, y)

        if BOTTOM in parts:
            self._line(x, bottom)
            bottom = self._bottom(parts[BOTTOM], x, bottom)

        for key, caption in ASIDES.items():
            if key in parts:
                self._line(x, bottom)
                bottom = self._aside(caption, parts[key], x, bottom)

        return bottom

    def _top(self, widget: Widget, part: Surface, x: int, y: int) -> int:
        paint = self.renderer
        left, top = x + PADDING, y + PADDING
        width = WIDTH - 2 * PADDING
        bottom = top
        subtitles = _components(part, "subtitle")

        # The contained layout has a picture in a box on top of the large one
        if (picture := part.slots.get("contained_image.image")) is not None:
            width -= PICTURE + TILE_GAP
            bottom = self._picture(picture, (left + width + TILE_GAP, top), PICTURE)
        elif (picture := part.slots.get("hero_image.image")) is not None:
            width -= HERO[0] - FADE
            # Inside the edge that marks a selected card
            self._picture(picture, (x + WIDTH - HERO[0] - 1, y + 1), HERO)
            bottom = y + HERO[1] - PADDING

        indent = 0

        if widget.icon:
            self._icon(widget.icon, (left, top), APP_ICON)
            indent = APP_ICON + ICON_GAP

        name = widget.name or tr("Widget ({application})", application=widget.application_id)
        top = paint.text((left + indent, top), name, HOST_INK, width - indent)
        top = max(top, y + PADDING + (APP_ICON if widget.icon else 0))
        title = "title.text" in part.slots
        text = title * paint.linespace(HEADING) + len(subtitles) * paint.linespace(CAPTION)
        # In the middle of what a picture leaves free under the name
        top += max(ROW_GAP, (bottom + PADDING - top - text - len(subtitles) * LABEL_GAP) // 2)

        if title:
            top = self._text(part, "title", (left, top), TITLE_INK, width) + LABEL_GAP

        for component in subtitles:
            top = self._text(part, component, (left, top), HOST_INK, width) + LABEL_GAP

        return max(top, bottom) + PADDING

    def _bottom(self, part: Surface, x: int, y: int) -> int:
        top = y + PADDING

        if any(name.startswith(("objective.", "progress.")) for name in part.slots):
            top = self._progress(part, x + PADDING, top)

        width = (WIDTH - 2 * PADDING - (COLUMNS - 1) * TILE_GAP) // COLUMNS
        stats = _components(part, "stat")

        for start in range(0, len(stats), COLUMNS):
            ends = [top]

            for column, component in enumerate(stats[start : start + COLUMNS]):
                left = x + PADDING + column * (width + TILE_GAP)
                end = self._text(part, component, (left, top), VALUE_INK, width)
                label = part.slots.get(f"{component}.label")

                if label is not None:
                    end = self._written(self._content(label), (left, end), LABEL_INK, width)

                ends.append(end)

            top = max(ends) + ROW_GAP

        return top - ROW_GAP + PADDING

    # The picture of a goal; beside it the bar, the name with the numbers, and the description
    def _progress(self, part: Surface, left: int, top: int) -> int:
        paint = self.renderer
        width = WIDTH - 2 * PADDING
        slots = part.slots
        bottom = top

        if (picture := slots.get("objective.image")) is not None:
            bottom = self._picture(picture, (left, top), SMALL_PICTURE)
            left += SMALL_PICTURE + TILE_GAP
            width -= SMALL_PICTURE + TILE_GAP

        current, goal = (slots.get(f"progress.{role}") for role in ("current", "max"))
        room = width

        if current is not None:
            paint.box((left, top, left + width, top + BAR_HEIGHT), TILE, BAR_HEIGHT // 2)
            done = round(width * self._share(current, goal))

            # A bar narrower than its round ends would be drawn as a blot
            if done >= BAR_HEIGHT:
                paint.box((left, top, left + done, top + BAR_HEIGHT), TEXT, BAR_HEIGHT // 2)

            top += BAR_HEIGHT + 2 * LABEL_GAP
            found = [
                content(slot, self.fields, exact=True)
                for slot in (current, goal)
                if slot is not None
            ]

            if issue := next((value.issue for value in found if value.issue), ""):
                top = paint.text((left, top), issue, NOTE_INK, width, NOTE_LINES)
            else:
                amount = "/".join(value.text for value in found)
                long = paint.measure(amount, VALUE_INK.font)
                room = max(0, width - long - TILE_GAP)
                below = paint.text((left + max(0, width - long), top), amount, VALUE_INK, width)
                bottom = max(bottom, below)

        if (slot := slots.get("objective.name")) is not None:
            top = self._written(self._content(slot), (left, top), VALUE_INK, room)

        if (slot := slots.get("objective.description")) is not None:
            top = self._written(self._content(slot), (left, top), HOST_INK, width)

        return max(top, bottom) + ROW_GAP

    def _share(self, current: Slot, goal: Slot | None) -> float:
        done, whole = (
            None if slot is None else _amount(self.fields.get(slot.value))
            for slot in (current, goal)
        )

        return min(1.0, max(0.0, done / whole)) if done and whole else 0.0

    def _aside(self, caption: str, part: Surface, x: int, y: int) -> int:
        left, width = x + PADDING, WIDTH - 2 * PADDING
        start = self.renderer.text((left, y + PADDING), caption, LABEL_INK, width) + LABEL_GAP
        picture = part.slots.get("contained_image.image") or part.slots.get("hero_image.image")
        top = bottom = start

        if picture is not None:
            bottom = self._picture(picture, (left, start), SMALL_PICTURE)
            left += SMALL_PICTURE + TILE_GAP
            width -= SMALL_PICTURE + TILE_GAP

        for component in _components(part, "stat"):
            top = self._text(part, component, (left, top), VALUE_INK, width)
            label = part.slots.get(f"{component}.label")

            if label is not None:
                top = self._written(self._content(label), (left, top), LABEL_INK, width)

        return max(top, bottom) + PADDING

    def _line(self, x: int, y: int) -> None:
        self.renderer.box((x, y, x + WIDTH, y + 1), TILE)

    def _content(self, slot: Slot) -> Content:
        return content(slot, self.fields)

    # The text of one component with the icon behind it; a subtitle has its label in front
    def _text(self, part: Surface, component: str, at: Point, ink: Ink, width: int) -> int:
        slots = part.slots
        slot = slots.get(f"{component}.value") or slots.get(f"{component}.text")
        found = Content() if slot is None else self._content(slot)
        label, icon = slots.get(f"{component}.label"), slots.get(f"{component}.icon")

        if component.startswith("subtitle") and label is not None and found.text:
            found = Content(text=f"{self._content(label).text}: {found.text}")

        image = "" if icon is None else self._content(icon).image
        room = width - (ICON + ICON_GAP if image else 0)
        bottom = self._written(found, at, ink, room)

        if image and found.text:
            line = self.renderer.fit(found.text, ink.font, room, 1)[0]
            beside = at[0] + self.renderer.measure(line, ink.font) + ICON_GAP
            self._icon(image, (beside, at[1]), ICON)

        return bottom

    def _written(self, found: Content, at: Point, ink: Ink, width: int) -> int:
        if found.issue:
            return self.renderer.text(at, found.issue, NOTE_INK, width, NOTE_LINES)

        return self.renderer.text(at, found.text, ink, width)

    def _icon(self, key: str, at: Point, size: int) -> None:
        image = self.images.rounded(key, size, 2, self.application_id)

        if image is not None:
            self.renderer.image(at, image)

    # Returns the bottom; a tile holds the place of a picture that is loading, broken or missing
    def _picture(self, slot: Slot, at: Point, size: Size) -> int:
        paint = self.renderer
        found = self._content(slot)
        left, top = at
        wide, high = (size, size) if isinstance(size, int) else size
        radius = FADED if size == HERO else RADIUS
        area: Box = (left, top, left + wide, top + high)

        if found.image:
            image = self.images.rounded(found.image, size, radius, self.application_id)

            if image is not None:
                paint.image(at, image)
                return top + high

        paint.box(area, TILE, RADIUS)
        failed = self.images.has_failed(found.image, size, radius, self.application_id)
        note = found.issue or (FAILED if failed else "")

        # Only a large tile has room for words, the editor marks the field in any case
        if note and size != SMALL_PICTURE:
            paint.text((left + 6, top + 6), note, NOTE_INK, wide - 12, TEXT_LINES)

        return top + high

    # A value as Discord would show it, then the editor's words for what is wrong with it
    def _value(self, field: WidgetField, left: int, top: int, width: int) -> int:
        paint = self.renderer
        issue = problem(field)
        value = field.value.strip()

        if field.kind is FieldType.IMAGE and value and issue is None:
            top = self._image(value, left, top, width)
        elif value:
            lines = TEXT_LINES if field.kind is FieldType.TEXT else 1
            top = paint.text((left, top), shown(field), VALUE_INK, width, lines)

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


# Components of one sort in the order of their numbers, "stat_2" before "stat_10"
def _components(part: Surface, sort: str) -> list[str]:
    names = {name.partition(".")[0] for name in part.slots if name.startswith(sort)}

    return sorted(names, key=lambda name: (len(name), name))


def _amount(field: WidgetField | None) -> float | None:
    if field is None:
        return None

    return milliseconds(field.value) if field.kind is FieldType.DURATION else number(field.value)
