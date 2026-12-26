import tkinter as tk
from tkinter import font as tkfont
from typing import Any

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.preview.applications import ApplicationStore
from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.gui.preview.renderer import (
    CARD,
    GREEN,
    TEXT,
    TILE,
    Ink,
    Point,
    Renderer,
)
from discord_profile_studio.gui.preview.widget_card import (
    CAPTION,
    FAILED,
    HOST_INK,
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
    ActivityType.PLAYING: tr("Playing"),
    ActivityType.LISTENING: tr("Listening to"),
    ActivityType.WATCHING: tr("Watching"),
    ActivityType.COMPETING: tr("Competing in"),
}
# The icon before the time since the start, a controller for the others
CLOCKS = {ActivityType.LISTENING: "music", ActivityType.WATCHING: "screen"}
# The activity types Discord draws a progress bar for
TRACKS = (ActivityType.LISTENING, ActivityType.WATCHING)
# Until the application's own name is known
PLACEHOLDER = tr("Application name")
PLACEHOLDER_INK = Ink(LABEL_INK.fill, TITLE_INK.font)
TIME_INK = Ink(GREEN, CAPTION)
ICON = 12
ICON_GAP = 4
TIME_GAP = 8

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


# Discord writes a time that runs as 2:02, and the ends of a bar as 02:02
def running(seconds: int) -> str:
    return duration(seconds).removeprefix("0")


class PresenceCard:
    def __init__(
        self, canvas: tk.Canvas, images: ImageStore, applications: ApplicationStore
    ) -> None:
        self.canvas: tk.Canvas = canvas
        self.images: ImageStore = images
        self.applications: ApplicationStore = applications
        self.tag: str = "presence-card"
        self.renderer: Renderer = Renderer(canvas, self.tag)

    # Every "since" mode starts at now, the real start is known only to the running presence
    def draw(self, presence: Presence, x: int, y: int, now: int) -> int:
        activity = to_payload(presence, started=now, connected=now, updated=now, now=now)
        paint = self.renderer
        background = paint.card((x, y, x + WIDTH, y), RADIUS)
        left = x + PADDING
        width = WIDTH - 2 * PADDING
        application = self.applications.get(presence.client_id)
        name = presence.name.strip() or application.name
        kind = presence.activity_type
        header = HEADERS[kind]

        # A game has its name as the title. Anything else has it up here, over its details
        if kind is not ActivityType.PLAYING and activity.get("details", "").strip():
            header = f"{header} {name or PLACEHOLDER}"

        top = paint.text((left, y + PADDING), header, HOST_INK, width) + ROW_GAP
        beside, bottom = left, top
        assets = {"large_image": application.icon} | activity.get("assets", {})

        if self._images(assets, presence.client_id, (left, top)):
            beside += LARGE + TILE_GAP
            bottom += LARGE

        before = self.canvas.find_withtag(paint.tag)
        lines = self._lines(activity, name, (beside, top), left + width - beside, now)

        # Lines shorter than the image stand at its middle
        if lines < bottom:
            for item in set(self.canvas.find_withtag(paint.tag)).difference(before):
                self.canvas.move(item, 0, (bottom - lines) // 2)

        bottom = max(bottom, lines)
        gap = ROW_GAP

        for button in activity.get("buttons", [])[:MAX_BUTTONS]:
            bottom = self._button(button["label"], (left, bottom + gap), width)
            gap = BUTTON_GAP

        bottom += PADDING
        paint.reshape(background, (x, y, x + WIDTH, bottom), RADIUS)

        return bottom - y

    def clear(self) -> None:
        self.renderer.clear()

    def _lines(self, activity: dict[str, Any], name: str, at: Point, width: int, now: int) -> int:
        paint = self.renderer
        left, top = at
        kind = activity["type"]
        music = kind == ActivityType.LISTENING
        details, state = (activity.get(key, "").strip() for key in ("details", "state"))
        title = name

        if kind != ActivityType.PLAYING:
            title, details = details or name, ""

        ink = TITLE_INK if title else PLACEHOLDER_INK
        top = paint.text(at, title or PLACEHOLDER, ink, width)
        times = activity.get("timestamps", {})
        start, end = times.get("start"), times.get("end")
        track = clock = None

        if start is not None and end is not None and kind in TRACKS:
            track = (now - start, end - start)
        elif end is not None:
            clock = ("hourglass", running(end - now))
        elif start is not None:
            clock = (CLOCKS.get(kind, "application"), running(now - start))

        if details:
            top = paint.text((left, top + LABEL_GAP), details, VALUE_INK, width)

        # Discord shows no party for music, and the text of the large image for nothing else
        if "party" in activity and not music:
            size = activity["party"]["size"]
            top = self._party(size, state, clock, (left, top + LABEL_GAP), width)
            clock = None
        elif state:
            top = paint.text((left, top + LABEL_GAP), state, VALUE_INK, width)

        if music and (album := activity.get("assets", {}).get("large_text", "")):
            top = paint.text((left, top + LABEL_GAP), album, VALUE_INK, width)

        at = (left, top + LABEL_GAP)

        if track is not None:
            return self._track(at, width, *track)

        return top if clock is None else self._clock(clock, at, width)

    # The state with the size of the party, and the time behind it
    def _party(
        self,
        size: list[int],
        state: str,
        clock: tuple[str, str] | None,
        at: Point,
        width: int,
    ) -> int:
        paint = self.renderer
        left, top = at
        party = tr("{size} of {maximum}", size=size[0], maximum=size[1])
        party = f" ({party})" if state else party
        behind = 0

        if clock is not None:
            behind = TIME_GAP + ICON + ICON_GAP + paint.measure(clock[1], TIME_INK.font)

        # Only the state is cut, the party and the time after it stay readable
        room = width - ICON - ICON_GAP - paint.measure(party, VALUE_INK.font) - behind
        shown = paint.fit(state, VALUE_INK.font, room, 1)[0] + party
        middle = (paint.linespace(VALUE_INK.font) - ICON) // 2
        paint.icon((left, top + middle), "party", ICON, TEXT)
        left += ICON + ICON_GAP
        bottom = paint.text((left, top), shown, VALUE_INK, width)

        if clock is not None:
            left += paint.measure(shown, VALUE_INK.font) + TIME_GAP
            down = (bottom - top - paint.linespace(TIME_INK.font)) // 2
            self._clock(clock, (left, top + down), width)

        return bottom

    def _clock(self, clock: tuple[str, str], at: Point, width: int) -> int:
        paint = self.renderer
        left, top = at
        icon, time = clock
        middle = (paint.linespace(TIME_INK.font) - ICON) // 2
        paint.icon((left, top + middle), icon, ICON, GREEN)

        return paint.text((left + ICON + ICON_GAP, top), time, TIME_INK, width)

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
        bottom = paint.text(at, before, HOST_INK, width)
        paint.text((right - measure(after), top), after, HOST_INK, width)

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
