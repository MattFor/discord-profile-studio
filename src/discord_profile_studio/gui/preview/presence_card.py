import tkinter as tk
from tkinter import font as tkfont
from typing import Any

from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.gui.preview.renderer import CARD, TEXT, TILE, Ink, Point, Renderer
from discord_profile_studio.gui.preview.widget_card import (
    CAPTION,
    FAILED,
    LABEL_GAP,
    LABEL_INK,
    LOADING,
    NOTE_INK,
    PADDING,
    RADIUS,
    ROW_GAP,
    STATE_INK,
    TILE_GAP,
    TITLE_INK,
    VALUE_INK,
    WIDTH,
)
from discord_profile_studio.models.presence import ActivityType, Presence
from discord_profile_studio.rpc.payload import to_payload

HEADERS = {
    ActivityType.PLAYING: "Playing",
    ActivityType.LISTENING: "Listening to",
    ActivityType.WATCHING: "Watching",
    ActivityType.COMPETING: "Competing in",
}
# The activity types Discord draws a progress bar for
TRACKS = (ActivityType.LISTENING, ActivityType.WATCHING)
# Discord shows the application's own name there, which is not known here
PLACEHOLDER = "Application name"
PLACEHOLDER_INK = Ink(LABEL_INK.fill, TITLE_INK.font)

LARGE = 64
SMALL = 24
# How far the small image sticks out of the large one
OVERHANG = 4
RING = 3
BAR_HEIGHT = 4
BAR_GAP = 6
BUTTON_PADDING = 6
BUTTON_GAP = 6
MAX_BUTTONS = 2
BROKEN = "!"


def duration(seconds: int) -> str:
    minutes, second = divmod(max(0, seconds), 60)
    hours, minute = divmod(minutes, 60)

    return f"{hours}:{minute:02}:{second:02}" if hours else f"{minute:02}:{second:02}"


class PresenceCard:
    def __init__(self, canvas: tk.Canvas, images: ImageStore) -> None:
        self.canvas: tk.Canvas = canvas
        self.images: ImageStore = images
        self.tag: str = "presence-card"
        self.renderer: Renderer = Renderer(canvas, self.tag)

    # Every "since" mode starts at now, the real start is known only to the running presence
    def draw(self, presence: Presence, x: int, y: int, now: int) -> int:
        activity = to_payload(presence, started=now, connected=now, updated=now, now=now)
        paint = self.renderer
        background = paint.card((x, y, x + WIDTH, y), RADIUS)
        left = x + PADDING
        width = WIDTH - 2 * PADDING
        header = HEADERS[presence.activity_type]
        top = paint.text((left, y + PADDING), header, LABEL_INK, width) + ROW_GAP
        beside, bottom = left, top

        if self._images(activity.get("assets", {}), presence.client_id, (left, top)):
            beside += LARGE + TILE_GAP
            bottom += LARGE

        bottom = max(bottom, self._lines(activity, (beside, top), left + width - beside, now))
        gap = ROW_GAP

        for button in activity.get("buttons", [])[:MAX_BUTTONS]:
            bottom = self._button(button["label"], (left, bottom + gap), width)
            gap = BUTTON_GAP

        bottom += PADDING
        paint.reshape(background, (x, y, x + WIDTH, bottom), RADIUS)

        return bottom - y

    def clear(self) -> None:
        self.renderer.clear()

    def _lines(self, activity: dict[str, Any], at: Point, width: int, now: int) -> int:
        paint = self.renderer
        left, top = at
        name = activity.get("name", "").strip()
        ink = TITLE_INK if name else PLACEHOLDER_INK
        top = paint.text(at, name or PLACEHOLDER, ink, width)
        state = activity.get("state", "")

        if "party" in activity:
            size, maximum = activity["party"]["size"]
            party = f" ({size} of {maximum})"
            # Only the state is cut, the party after it stays readable
            room = width - tkfont.nametofont(VALUE_INK.font, root=self.canvas).measure(party)
            state = paint.fit(state, VALUE_INK.font, room, 1)[0] + party

        for line in (activity.get("details", ""), state):
            if line.strip():
                top = paint.text((left, top + LABEL_GAP), line, VALUE_INK, width)

        times = activity.get("timestamps", {})
        start, end = times.get("start"), times.get("end")
        at = (left, top + LABEL_GAP)

        if start is not None and end is not None and activity["type"] in TRACKS:
            return self._track(at, width, now - start, end - start)

        if end is not None:
            return paint.text(at, f"{duration(end - now)} left", STATE_INK, width)

        if start is not None:
            return paint.text(at, f"{duration(now - start)} elapsed", STATE_INK, width)

        return top

    # The time played, a bar and the full length on one line
    def _track(self, at: Point, width: int, played: int, length: int) -> int:
        paint = self.renderer
        left, top = at
        right = left + width
        length = max(0, length)
        played = min(max(0, played), length)
        measure = tkfont.nametofont(CAPTION, root=self.canvas).measure
        # A third each, so the bar keeps its place whatever the numbers are
        before, after = (
            paint.fit(duration(value), CAPTION, width // 3, 1)[0] for value in (played, length)
        )
        bottom = paint.text(at, before, STATE_INK, width)
        paint.text((right - measure(after), top), after, STATE_INK, width)

        start = left + measure(before) + BAR_GAP
        end = right - measure(after) - BAR_GAP
        done = start + (end - start) * played // length if length else end
        above = (top + bottom - BAR_HEIGHT) // 2
        paint.box((start, above, end, above + BAR_HEIGHT), TILE, BAR_HEIGHT // 2)

        if done > start:
            paint.box((start, above, done, above + BAR_HEIGHT), TEXT, BAR_HEIGHT // 2)

        return bottom

    def _button(self, label: str, at: Point, width: int) -> int:
        paint = self.renderer
        left, top = at
        bottom = top + paint.linespace(VALUE_INK.font) + 2 * BUTTON_PADDING
        paint.box((left, top, left + width, bottom), TILE, RADIUS // 2)
        middle = (left + width // 2, (top + bottom) // 2)
        self._centred(middle, label, VALUE_INK, width - 2 * BUTTON_PADDING)

        return bottom

    # False when there is no image, so the text can take the full width
    def _images(self, assets: dict[str, str], client_id: str, at: Point) -> bool:
        large, small = assets.get("large_image", ""), assets.get("small_image", "")

        if not large and not small:
            return False

        left, top = at

        if not self._image(large or small, client_id, at, LARGE, RADIUS):
            paint = self.renderer
            paint.box((left, top, left + LARGE, top + LARGE), TILE, RADIUS)
            failed = self.images.has_failed(large or small, LARGE, RADIUS, client_id)
            middle = (left + LARGE // 2, top + LARGE // 2)
            self._centred(middle, FAILED if failed else LOADING, STATE_INK, LARGE - 4, 2)

        if large and small:
            offset = LARGE + OVERHANG - SMALL
            self._badge(small, client_id, (left + offset, top + offset))

        return True

    def _badge(self, key: str, client_id: str, at: Point) -> None:
        self._circle(at, CARD, RING)

        if self._image(key, client_id, at, SMALL, SMALL):
            return

        self._circle(at, TILE)

        if self.images.has_failed(key, SMALL, SMALL, client_id):
            middle = (at[0] + SMALL // 2, at[1] + SMALL // 2)
            self._centred(middle, BROKEN, NOTE_INK, SMALL)

    def _image(self, key: str, client_id: str, at: Point, size: int, radius: int) -> bool:
        image = self.images.rounded(key, size, radius, client_id)

        if image is not None:
            self.renderer.image(at, image)

        return image is not None

    def _circle(self, at: Point, fill: str, margin: int = 0) -> None:
        x, y = at
        area = (x - margin, y - margin, x + SMALL + margin, y + SMALL + margin)
        paint = self.renderer
        self.canvas.create_oval(*area, fill=paint.colour(fill), outline="", tags=paint.tags(fill))

    def _centred(self, at: Point, text: str, ink: Ink, width: int, lines: int = 1) -> None:
        paint = self.renderer
        shown = "\n".join(paint.fit(text, ink.font, width, lines))
        self.canvas.create_text(
            *at,
            text=shown,
            fill=paint.colour(ink.fill),
            font=ink.font,
            justify="center",
            tags=paint.tags(ink.fill),
        )
