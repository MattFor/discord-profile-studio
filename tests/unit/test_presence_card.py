import tkinter as tk
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageTk

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.preview import (
    applications as applications_module,
    images as images_module,
)
from discord_profile_studio.gui.preview.applications import UNKNOWN, ApplicationStore
from discord_profile_studio.gui.preview.images import ImageStore, Size
from discord_profile_studio.gui.preview.presence_card import (
    BROKEN,
    LARGE,
    OVERHANG,
    PLACEHOLDER,
    SMALL,
    PresenceCard,
    duration,
    running,
)
from discord_profile_studio.gui.preview.renderer import CARD, ELLIPSIS, GREEN, LIGHT
from discord_profile_studio.gui.preview.widget_card import (
    FAILED,
    LOADING,
    MUTED,
    PADDING,
    RADIUS,
    TEXT,
    TILE,
    TILE_GAP,
    WIDTH,
    WidgetCard,
)
from discord_profile_studio.models import (
    ActivityType,
    Asset,
    Button,
    Party,
    Presence,
    TimestampMode,
    Timestamps,
    Widget,
)
from discord_profile_studio.rpc.assets import Application

NOW = 1_700_000_000
LARGE_KEY = "cover"
SMALL_KEY = "https://cdn.example.com/badge.png"
CLIENT_ID = "123456789012345678"
APP_ICON = "https://example.com/icon.png"
ROUNDED = (LARGE_KEY, LARGE, RADIUS, CLIENT_ID)
CIRCLE = (SMALL_KEY, SMALL, SMALL, CLIENT_ID)

FULL = Presence(
    client_id=CLIENT_ID,
    name="Factorio",
    details="Building a base",
    state="In a group",
    large_image=Asset(LARGE_KEY),
    small_image=Asset(SMALL_KEY),
    party=Party(2, 5),
    timestamps=Timestamps(TimestampMode.CUSTOM, start=NOW - 65),
    buttons=[Button("Watch", "https://a.example"), Button("Join", "https://b.example")],
)


class FakeImages(ImageStore):
    def __init__(self, root: tk.Tk, path: Path) -> None:
        super().__init__(path, root, lambda: None)
        self.ready: dict[tuple[str, int, int, str], ImageTk.PhotoImage] = {}
        self.broken: set[tuple[str, int, int, str]] = set()
        self.asked: list[tuple[str, int, int, str]] = []

    def rounded(
        self, key: str | Path, size: Size, radius: int, client_id: str = ""
    ) -> ImageTk.PhotoImage | None:
        assert isinstance(key, str)
        assert isinstance(size, int)
        self.asked.append((key, size, radius, client_id))
        return self.ready.get((key, size, radius, client_id))

    def has_failed(self, key: str, size: Size, radius: int, client_id: str = "") -> bool:
        return (key, size, radius, client_id) in self.broken

    def load(self, *names: tuple[str, int, int, str]) -> None:
        for name in names:
            picture = Image.new("RGBA", (name[1], name[1]), "red")
            self.ready[name] = ImageTk.PhotoImage(picture, master=self.owner)


@pytest.fixture
def canvas(root: tk.Tk) -> tk.Canvas:
    return tk.Canvas(root)


@pytest.fixture
def images(root: tk.Tk, tmp_path: Path) -> FakeImages:
    return FakeImages(root, tmp_path)


@pytest.fixture
def applications(root: tk.Tk) -> Iterator[ApplicationStore]:
    store = ApplicationStore(root, lambda: None)
    yield store
    store.close()


@pytest.fixture
def card(canvas: tk.Canvas, images: FakeImages, applications: ApplicationStore) -> PresenceCard:
    return PresenceCard(canvas, images, applications)


def option(card: PresenceCard, item: int, name: str) -> str:
    return card.canvas.itemcget(item, name)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]


def items(card: PresenceCard, kind: str) -> list[int]:
    return [
        item
        for item in card.canvas.find_withtag(card.tag)
        if card.canvas.type(item) == kind  # pyright: ignore[reportUnnecessaryComparison]
    ]


def texts(card: PresenceCard) -> list[str]:
    return [option(card, item, "text") for item in items(card, "text")]


def fills(card: PresenceCard, kind: str) -> list[str]:
    return [option(card, item, "fill") for item in items(card, kind)]


# The coloured icons, by name
def icons(card: PresenceCard) -> list[tuple[str, str]]:
    return [(name, fill) for name, _, fill in card.renderer.icons.values()]


def wait_ms(root: tk.Tk, ms: int) -> None:
    over = tk.BooleanVar(root)
    root.after(ms, lambda: over.set(True))
    root.wait_variable(over)


def pictures(card: PresenceCard) -> list[int]:
    return [item for item in items(card, "image") if item not in card.renderer.icons]


def left_of(card: PresenceCard, text: str) -> int:
    item = items(card, "text")[texts(card).index(text)]
    return int(card.canvas.coords(item)[0])


def timed(kind: ActivityType, start: int | None, end: int | None) -> Presence:
    return Presence(
        name="X", activity_type=kind, timestamps=Timestamps(TimestampMode.CUSTOM, start, end)
    )


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(-5, "00:00"), (0, "00:00"), (65, "01:05"), (3600, "1:00:00"), (90_061, "25:01:01")],
)
def test_duration_shows_hours_only_when_there_are_any(seconds: int, shown: str):
    assert duration(seconds) == shown


@pytest.mark.parametrize(
    ("seconds", "shown"), [(0, "0:00"), (65, "1:05"), (754, "12:34"), (4500, "1:15:00")]
)
def test_a_running_time_has_no_zero_in_front(seconds: int, shown: str):
    assert running(seconds) == shown


@pytest.mark.gui
def test_an_empty_presence_shows_a_muted_placeholder_name(card: PresenceCard, images: FakeImages):
    card.draw(Presence(), 0, 0, NOW)

    assert texts(card) == ["Playing", PLACEHOLDER]
    assert fills(card, "text") == [TEXT, MUTED]
    assert images.asked == []
    assert left_of(card, PLACEHOLDER) == PADDING


@pytest.mark.gui
def test_a_full_presence_shows_every_line_in_order(card: PresenceCard, images: FakeImages):
    images.load(ROUNDED, CIRCLE)

    card.draw(FULL, 0, 0, NOW)

    assert texts(card) == [
        "Playing",
        "Factorio",
        "Building a base",
        "In a group (2 of 5)",
        "1:05",
        "Watch",
        "Join",
    ]
    assert icons(card) == [("party", TEXT), ("application", GREEN)]
    # The time stands behind the party, on one line
    state, time = (card.canvas.bbox(item) for item in items(card, "text")[3:5])
    assert state[2] < time[0]
    assert state[1] <= time[1]
    assert time[3] <= state[3]


# What Discord 1.0.177 drew for each of these, on 2026-12-26
@pytest.mark.gui
@pytest.mark.parametrize(
    ("kind", "lines"),
    [
        (ActivityType.PLAYING, ["Playing", "App", "Details", "State"]),
        (ActivityType.LISTENING, ["Listening to App", "Details", "State", "Album"]),
        (ActivityType.WATCHING, ["Watching App", "Details", "State"]),
        (ActivityType.COMPETING, ["Competing in App", "Details", "State"]),
    ],
)
def test_only_a_game_has_its_name_as_the_title(
    card: PresenceCard, images: FakeImages, kind: ActivityType, lines: list[str]
):
    images.load(ROUNDED)
    presence = Presence(
        client_id=CLIENT_ID,
        name="App",
        activity_type=kind,
        details="Details",
        state="State",
        large_image=Asset(LARGE_KEY, text="Album"),
    )

    card.draw(presence, 0, 0, NOW)

    assert texts(card) == lines


@pytest.mark.gui
def test_the_name_of_the_application_stands_in(
    card: PresenceCard,
    images: FakeImages,
    applications: ApplicationStore,
    monkeypatch: pytest.MonkeyPatch,
):
    asked: list[str] = []

    def look_up(client_id: str) -> Application:
        asked.append(client_id)
        return Application("The Watcher", APP_ICON)

    monkeypatch.setattr(applications_module, "DEBOUNCE_MS", 1)
    monkeypatch.setattr(applications_module, "application", look_up)
    arrived = tk.BooleanVar(card.canvas)
    applications.on_change = lambda: arrived.set(True)

    # An ID that is still being typed is not looked up
    card.draw(Presence(client_id=CLIENT_ID[:9]), 0, 0, NOW)
    assert applications.timer is None
    card.draw(Presence(client_id=CLIENT_ID), 0, 0, NOW)
    card.canvas.wait_variable(arrived)
    card.clear()
    card.draw(Presence(client_id=CLIENT_ID), 0, 0, NOW)

    assert texts(card) == ["Playing", LOADING, "The Watcher"]
    # Its icon stands in for the pictures
    assert APP_ICON in {key for key, *_ in images.asked}
    assert asked == [CLIENT_ID]


@pytest.mark.gui
def test_a_few_lines_stand_at_the_middle_of_the_image(card: PresenceCard, images: FakeImages):
    images.load(ROUNDED)
    presence = Presence(client_id=CLIENT_ID, name="App", large_image=Asset(LARGE_KEY))

    card.draw(presence, 0, 0, NOW)

    [picture] = [card.canvas.bbox(item) for item in pictures(card)]
    title = card.canvas.bbox(items(card, "text")[1])
    assert title[1] + title[3] == pytest.approx(picture[1] + picture[3], abs=4)


@pytest.mark.gui
def test_music_shows_no_party(card: PresenceCard):
    presence = Presence(
        name="App", activity_type=ActivityType.LISTENING, state="State", party=Party(2, 5)
    )

    card.draw(presence, 0, 0, NOW)

    assert texts(card) == ["Listening to", "App", "State"]


@pytest.mark.gui
def test_a_name_that_could_not_be_looked_up_is_asked_for_once(
    root: tk.Tk, applications: ApplicationStore, monkeypatch: pytest.MonkeyPatch
):
    asked: list[str] = []

    def look_up(client_id: str) -> Application:
        asked.append(client_id)
        raise OSError

    monkeypatch.setattr(applications_module, "DEBOUNCE_MS", 1)
    monkeypatch.setattr(applications_module, "application", look_up)

    for _ in range(3):
        assert applications.get(CLIENT_ID) == UNKNOWN
        wait_ms(root, 80)

    assert asked == [CLIENT_ID]
    applications.retry()
    applications.get(CLIENT_ID)
    wait_ms(root, 80)
    assert asked == [CLIENT_ID, CLIENT_ID]


@pytest.mark.gui
def test_the_icons_follow_the_theme(root: tk.Tk, card: PresenceCard):
    theme.apply(root, "dark")
    card.canvas.pack()
    root.deiconify()
    root.wait_visibility(card.canvas)
    card.draw(FULL, 0, 0, NOW)
    before = [option(card, item, "image") for item in card.renderer.icons]

    theme.apply(root, "light")
    root.update()

    after = [option(card, item, "image") for item in card.renderer.icons]
    assert len(after) == 2
    assert not set(before) & set(after)


@pytest.mark.gui
@pytest.mark.parametrize(
    ("kind", "header"),
    [
        (ActivityType.PLAYING, "Playing"),
        (ActivityType.LISTENING, "Listening to"),
        (ActivityType.WATCHING, "Watching"),
        (ActivityType.COMPETING, "Competing in"),
    ],
)
def test_the_header_names_the_activity_type(card: PresenceCard, kind: ActivityType, header: str):
    card.draw(Presence(name="X", activity_type=kind), 0, 0, NOW)

    assert texts(card) == [header, "X"]


@pytest.mark.gui
def test_a_party_without_a_state_stands_alone(card: PresenceCard):
    card.draw(Presence(name="X", party=Party(2, 5)), 0, 0, NOW)

    assert texts(card) == ["Playing", "X", "2 of 5"]


@pytest.mark.gui
def test_a_half_filled_button_is_not_drawn(card: PresenceCard):
    buttons = [
        Button("No link"),
        Button("", "https://a.example"),
        Button("Go", "https://b.example"),
    ]

    card.draw(Presence(name="X", buttons=buttons), 0, 0, NOW)

    assert texts(card) == ["Playing", "X", "Go"]


@pytest.mark.gui
def test_at_most_two_buttons_are_drawn(card: PresenceCard):
    buttons = [Button(label, "https://a.example") for label in ("One", "Two", "Three")]

    card.draw(Presence(name="X", buttons=buttons), 0, 0, NOW)

    assert texts(card) == ["Playing", "X", "One", "Two"]


@pytest.mark.gui
@pytest.mark.parametrize(
    ("presence", "icon", "shown"),
    [
        (timed(ActivityType.PLAYING, NOW - 65, None), "application", "1:05"),
        (timed(ActivityType.PLAYING, None, NOW + 65), "hourglass", "1:05"),
        (timed(ActivityType.PLAYING, NOW - 65, NOW + 30), "hourglass", "0:30"),
        (timed(ActivityType.PLAYING, NOW + 30, None), "hourglass", "0:30"),
        (timed(ActivityType.PLAYING, None, NOW - 30), "hourglass", "0:00"),
        (timed(ActivityType.LISTENING, NOW - 65, None), "music", "1:05"),
        (timed(ActivityType.WATCHING, NOW - 65, None), "screen", "1:05"),
        (timed(ActivityType.WATCHING, None, NOW + 65), "hourglass", "1:05"),
        (timed(ActivityType.COMPETING, NOW - 65, None), "application", "1:05"),
    ],
)
def test_time_is_elapsed_for_a_start_and_remaining_for_an_end(
    card: PresenceCard, presence: Presence, icon: str, shown: str
):
    card.draw(presence, 0, 0, NOW)

    assert texts(card)[2:] == [shown]
    assert icons(card) == [(icon, GREEN)]
    assert fills(card, "text")[2:] == [GREEN]
    assert len(items(card, "polygon")) == 1


@pytest.mark.gui
@pytest.mark.parametrize(
    "mode", [TimestampMode.SINCE_START, TimestampMode.SINCE_CONNECT, TimestampMode.SINCE_UPDATE]
)
def test_since_modes_show_zero(card: PresenceCard, mode: TimestampMode):
    card.draw(Presence(name="X", timestamps=Timestamps(mode)), 0, 0, NOW)

    assert texts(card)[2:] == ["0:00"]


@pytest.mark.gui
@pytest.mark.parametrize("kind", [ActivityType.LISTENING, ActivityType.WATCHING])
def test_a_track_fills_its_bar_by_the_time_played(card: PresenceCard, kind: ActivityType):
    card.draw(timed(kind, NOW - 60, NOW + 180), 0, 0, NOW)

    _, bar, done = items(card, "polygon")
    left, _, right, _ = card.canvas.bbox(bar)
    start, _, reached, _ = card.canvas.bbox(done)
    assert texts(card)[2:] == ["01:00", "04:00"]
    assert fills(card, "polygon") == [CARD, TILE, TEXT]
    assert start == left
    assert (reached - start) / (right - left) == pytest.approx(0.25, abs=0.03)


@pytest.mark.gui
@pytest.mark.parametrize(
    ("start", "end", "shown", "bars"),
    [
        (NOW - 300, NOW - 60, ["04:00", "04:00"], 2),
        (NOW + 60, NOW + 120, ["00:00", "01:00"], 1),
        (NOW, NOW - 60, ["00:00", "00:00"], 2),
    ],
)
def test_a_track_outside_its_times_stays_inside_the_bar(
    card: PresenceCard, start: int, end: int, shown: list[str], bars: int
):
    card.draw(timed(ActivityType.LISTENING, start, end), 0, 0, NOW)

    assert texts(card)[2:] == shown
    assert len(items(card, "polygon")) == 1 + bars


@pytest.mark.gui
def test_loading_images_show_a_tile_and_an_empty_circle(card: PresenceCard, images: FakeImages):
    card.draw(FULL, 0, 0, NOW)

    assert images.asked == [ROUNDED, CIRCLE]
    assert LOADING in texts(card)
    assert BROKEN not in texts(card)
    assert fills(card, "oval") == [CARD, TILE]
    assert pictures(card) == []


@pytest.mark.gui
def test_failed_images_say_so(card: PresenceCard, images: FakeImages):
    images.broken = {ROUNDED, CIRCLE}

    card.draw(FULL, 0, 0, NOW)

    assert FAILED in [text.replace("\n", " ") for text in texts(card)]
    assert BROKEN in texts(card)


@pytest.mark.gui
def test_loaded_images_replace_the_tiles(card: PresenceCard, images: FakeImages):
    images.load(ROUNDED, CIRCLE)

    card.draw(FULL, 0, 0, NOW)

    large, small = (card.canvas.bbox(item) for item in pictures(card))
    assert (large[0], large[2] - large[0]) == (PADDING, LARGE)
    assert (small[2], small[3]) == (large[2] + OVERHANG, large[3] + OVERHANG)
    assert small[2] - small[0] == SMALL
    assert fills(card, "oval") == [CARD]


@pytest.mark.gui
def test_nothing_moves_when_images_arrive_or_fail(card: PresenceCard, images: FakeImages):
    loading = (card.draw(FULL, 0, 0, NOW), left_of(card, "Factorio"))
    card.clear()
    images.broken = {ROUNDED, CIRCLE}
    failed = (card.draw(FULL, 0, 0, NOW), left_of(card, "Factorio"))
    card.clear()
    images.load(ROUNDED, CIRCLE)
    loaded = (card.draw(FULL, 0, 0, NOW), left_of(card, "Factorio"))

    assert loading == failed == loaded
    assert loaded[1] == PADDING + LARGE + TILE_GAP


@pytest.mark.gui
def test_a_small_image_alone_takes_the_place_of_the_large_one(
    card: PresenceCard, images: FakeImages
):
    card.draw(replace(FULL, large_image=Asset()), 0, 0, NOW)

    assert images.asked == [(SMALL_KEY, LARGE, RADIUS, CLIENT_ID)]
    assert items(card, "oval") == []
    assert left_of(card, "Factorio") == PADDING + LARGE + TILE_GAP


@pytest.mark.gui
@pytest.mark.parametrize("presence", [Presence(), FULL, replace(FULL, buttons=[], details="")])
def test_the_returned_height_is_the_drawn_height(card: PresenceCard, presence: Presence):
    height = card.draw(presence, 10, 20, NOW)

    assert card.canvas.bbox(card.tag) == pytest.approx((10, 20, 10 + WIDTH, 20 + height), abs=2)


@pytest.mark.gui
def test_long_text_ends_in_an_ellipsis_inside_the_card(card: PresenceCard, images: FakeImages):
    long = "lorem ipsum dolor " * 20
    presence = replace(
        FULL, name=long, details=long, state=long, buttons=[Button(long, "https://a.example")]
    )
    images.load(ROUNDED, CIRCLE)

    card.draw(presence, 0, 0, NOW)

    _, name, details, state, _, label = texts(card)
    assert all(text.endswith(ELLIPSIS) for text in (name, details, label))
    assert state.startswith("lorem")
    assert state.endswith(f"{ELLIPSIS} (2 of 5)")
    spans = [card.canvas.bbox(item) for item in items(card, "text")]
    assert min(left for left, *_ in spans) >= PADDING - 2
    assert max(right for _, _, right, _ in spans) <= WIDTH - PADDING + 2


@pytest.mark.gui
def test_clear_removes_only_its_own_items(card: PresenceCard, images: FakeImages):
    other = WidgetCard(card.canvas, images)
    other.draw(Widget("1", "Stats"), 0, 300)
    kept = card.canvas.find_withtag(other.tag)
    card.draw(FULL, 0, 0, NOW)

    card.clear()

    assert card.canvas.find_all() == kept


@pytest.mark.gui
def test_drawing_again_keeps_both_images_through_prune(
    root: tk.Tk,
    canvas: tk.Canvas,
    applications: ApplicationStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(images_module, "KEEP", 0)
    store = ImageStore(tmp_path, root, lambda: None)
    card = PresenceCard(canvas, store, applications)
    card.draw(FULL, 0, 0, NOW)
    drawn = set(store.wanted)
    for name in drawn:
        picture = Image.new("RGBA", (LARGE, LARGE), "red")
        store.images[name] = ImageTk.PhotoImage(picture, master=root)
    store.wanted.clear()
    card.clear()

    card.draw(FULL, 0, 0, NOW)
    store.prune()

    assert len(drawn) == 2
    assert store.images.keys() == drawn
    store.close()


@pytest.mark.gui
def test_a_card_drawn_in_the_light_theme_uses_only_light_colours(
    root: tk.Tk, card: PresenceCard, images: FakeImages
):
    images.broken.update({ROUNDED, CIRCLE})
    theme.apply(root, "light")

    card.draw(FULL, 0, 0, NOW)

    used = {fill for kind in ("text", "polygon", "oval") for fill in fills(card, kind)}
    assert used == set(LIGHT.values())
