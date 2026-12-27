import gc
import io
import threading
import time
import tkinter as tk
from collections.abc import Iterator
from pathlib import Path
from tkinter import font as tkfont
from typing import cast

import pytest
from PIL import EpsImagePlugin, Image, ImageTk
from pytest_mock import MockerFixture

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.preview import images as images_module, panel as panel_module
from discord_profile_studio.gui.preview.images import FADE, FADED, ImageStore
from discord_profile_studio.gui.preview.panel import EMPTY, MARGIN, SCROLL_STEP, PreviewPanel
from discord_profile_studio.gui.preview.presence_card import LARGE
from discord_profile_studio.gui.preview.renderer import CARD, ELLIPSIS, LIGHT, LIGHT_EDGE
from discord_profile_studio.gui.preview.widget_card import (
    BODY,
    ERROR,
    FAILED,
    HERO as HERO_SIZE,
    LOADING,
    MUTED,
    PADDING,
    RADIUS,
    SMALL_PICTURE,
    TEXT,
    TEXT_LINES,
    TILE,
    TILE_GAP,
    TILE_HEIGHT,
    WIDTH,
    WidgetCard,
)
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import (
    Asset,
    Button,
    Favourite,
    FieldType,
    Presence,
    Slot,
    Source,
    Surface,
    TimestampMode,
    Timestamps,
    Widget,
    WidgetField,
)
from tests.conftest import FakeWeb
from tests.unit.test_theme import contrast

pytestmark = [pytest.mark.gui, pytest.mark.usefixtures("web")]

URL = "https://cdn.example.com/a.png"
BESIDE_PRESENCE = "!presence-card"
LONG = " ".join(["lorem ipsum dolor sit amet"] * 20)

STATS = Widget(
    "1",
    "Stats",
    [
        WidgetField("rank", FieldType.TEXT, "Gold"),
        WidgetField("level", FieldType.NUMBER, "7"),
        WidgetField("cover", FieldType.IMAGE, URL),
    ],
)
ART = Widget("1", "Art", [WidgetField("cover", FieldType.IMAGE, URL)])


@pytest.fixture(autouse=True)
def cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(panel_module, "cache_dir", lambda: tmp_path)


@pytest.fixture(autouse=True)
def collected() -> Iterator[None]:
    gc.collect()
    gc.disable()
    yield
    gc.enable()
    gc.collect()


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images_module, "DEBOUNCE_MS", 1)


@pytest.fixture
def canvas(root: tk.Tk) -> tk.Canvas:
    return tk.Canvas(root)


@pytest.fixture
def changes() -> list[None]:
    return []


@pytest.fixture
def images(root: tk.Tk, tmp_path: Path, changes: list[None]) -> ImageStore:
    return ImageStore(tmp_path, root, lambda: changes.append(None))


@pytest.fixture
def panel(root: tk.Tk, state: AppState) -> PreviewPanel:
    panel = PreviewPanel(root, state)
    panel.build()
    return panel


def option(canvas: tk.Canvas, item: int, name: str) -> str:
    return canvas.itemcget(item, name)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]


def items_of(canvas: tk.Canvas, kind: str, tag: str = "all") -> list[int]:
    return [
        item
        for item in canvas.find_withtag(tag)
        if canvas.type(item) == kind  # pyright: ignore[reportUnnecessaryComparison]
    ]


def texts(canvas: tk.Canvas, tag: str = "all") -> list[str]:
    return [option(canvas, item, "text") for item in items_of(canvas, "text", tag)]


def fill_of(canvas: tk.Canvas, text: str) -> str:
    return next(
        option(canvas, item, "fill")
        for item in items_of(canvas, "text")
        if option(canvas, item, "text") == text
    )


def image_items(canvas: tk.Canvas) -> list[int]:
    board = canvas.find_withtag("drawing-board")
    return [item for item in items_of(canvas, "image") if item not in board]


# Those of the widgets, the presence above them has icons too
def card_images(panel: PreviewPanel) -> list[int]:
    tags = {card.tag for card in panel.cards}
    return [i for i in image_items(panel.canvas) if tags & set(panel.canvas.gettags(i))]


def png(width: int = 64, height: int = 64) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(buffer, "PNG")
    return buffer.getvalue()


def cached(images: ImageStore, data: bytes) -> Path:
    path = images.cache.path_for(URL)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def settle(root: tk.Tk, images: ImageStore) -> None:
    deadline = time.monotonic() + 5

    while images.timer is not None or images.pending:
        assert time.monotonic() < deadline, "the download never finished"
        root.update()
        time.sleep(0.01)


def transparent(root: tk.Tk, image: object, x: int, y: int) -> bool:
    return bool(root.tk.call(str(image), "transparency", "get", x, y))


def colour(root: tk.Tk, image: object, x: int, y: int) -> tuple[int, int, int]:
    red, green, blue = root.tk.call(str(image), "get", x, y)
    return int(red), int(green), int(blue)


def one(kind: FieldType, value: str, name: str = "value") -> Widget:
    return Widget("1", "Stats", [WidgetField(name, kind, value)])


def test_card_shows_the_app_name_and_every_field(canvas: tk.Canvas, images: ImageStore):
    WidgetCard(canvas, images).draw(STATS, 0, 0)

    assert texts(canvas) == [
        "Stats",
        "rank",
        "Gold",
        "level",
        "7",
        "cover",
        "cdn.example.com",
        LOADING,
    ]


def test_card_returns_the_height_it_covers(canvas: tk.Canvas, images: ImageStore):
    card = WidgetCard(canvas, images)

    height = card.draw(STATS, 10, 20)

    left, top, right, bottom = canvas.bbox(card.tag)
    assert (left, top, right, bottom) == pytest.approx((10, 20, 10 + WIDTH, 20 + height), abs=2)
    assert height > WidgetCard(canvas, images).draw(Widget("2", "Clock"), 0, 0)


def test_card_marks_missing_values_with_the_editors_words(canvas: tk.Canvas, images: ImageStore):
    fields = [WidgetField("rank"), WidgetField("cover", FieldType.IMAGE)]

    WidgetCard(canvas, images).draw(Widget("1", "", fields), 0, 0)

    assert texts(canvas) == ["Widget (1)", "rank", "No value yet", "cover", "No value yet"]
    assert [
        option(canvas, item, "fill")
        for item in items_of(canvas, "text")
        if option(canvas, item, "text") == "No value yet"
    ] == [ERROR, ERROR]
    assert images.wanted == set()


def test_card_shows_an_invalid_number_as_typed_and_marks_it(
    canvas: tk.Canvas,
    images: ImageStore,
):
    WidgetCard(canvas, images).draw(one(FieldType.NUMBER, "lots"), 0, 0)

    assert texts(canvas) == ["Stats", "value", "lots", "Expected a number"]
    assert fill_of(canvas, "Expected a number") == ERROR


@pytest.mark.parametrize(
    "value",
    [
        "https://[",
        "https://example.com\N{FULLWIDTH COLON}443/a.png",
        "a.png",
        "https://",
        "ftp://x.com/a.png",
    ],
)
def test_card_marks_an_image_value_that_is_no_url(
    canvas: tk.Canvas,
    images: ImageStore,
    value: str,
):
    card = WidgetCard(canvas, images)

    card.draw(one(FieldType.IMAGE, value, "cover"), 0, 0)

    assert texts(canvas) == ["Stats", "cover", value, "Expected an image URL"]
    assert TILE not in [option(canvas, item, "fill") for item in canvas.find_withtag(card.tag)]
    assert images.wanted == set()


def test_card_draws_an_image_as_a_tile_naming_its_host(canvas: tk.Canvas, images: ImageStore):
    card = WidgetCard(canvas, images)

    card.draw(ART, 0, 0)

    assert TILE in [option(canvas, item, "fill") for item in canvas.find_withtag(card.tag)]
    assert fill_of(canvas, LOADING) == MUTED


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("7", "7"),
        (" 007 ", "7"),
        ("+5", "5"),
        ("-12", "-12"),
        ("-0", "0"),
        ("7.50", "7.5"),
        ("1e3", "1K"),
        ("1_050", "1.1K"),
        ("0.0000001", "0.0000001"),
        ("12345678901234567890", "12,345,679T"),
    ],
)
def test_card_shows_a_number_the_way_discord_writes_it(
    canvas: tk.Canvas,
    images: ImageStore,
    typed: str,
    shown: str,
):
    WidgetCard(canvas, images).draw(one(FieldType.NUMBER, typed), 0, 0)

    assert texts(canvas) == ["Stats", "value", shown]


def field(name: str, kind: FieldType = FieldType.TEXT, fallback: Slot | None = None) -> Slot:
    return Slot(Source.DATA, kind, name, fallback)


HERO = Surface(
    "widget_top_hero",
    {
        "hero_image.image": field("hero", FieldType.IMAGE),
        "title.text": field("player"),
        "subtitle_1.label": Slot(value="Main"),
        "subtitle_1.text": field("main"),
        "subtitle_1.icon": Slot(Source.ASSET, FieldType.IMAGE, "badge"),
        "subtitle_2.text": Slot(value="Season 3"),
    },
)
STATS_GRID = Surface(
    "widget_bottom_stats",
    {
        # Discord sends the components in no fixed order
        "stat_4.value": field("total_kills", FieldType.NUMBER),
        "stat_4.label": Slot(value="KOs"),
        "stat_1.value": field("rank_name", fallback=Slot(value="Unranked")),
        "stat_1.label": Slot(value="Season high"),
        "stat_2.value": field("played", FieldType.DURATION),
        "stat_2.label": Slot(value="Time played"),
        "stat_3.value": field("total_wins", FieldType.NUMBER),
    },
)
GOAL = Surface(
    "widget_bottom_progress",
    {
        "objective.image": field("cover", FieldType.IMAGE),
        "objective.name": field("goal"),
        "objective.description": Slot(value="Chapter 9"),
        "progress.current": field("done", FieldType.NUMBER),
        "progress.max": field("all", FieldType.NUMBER),
    },
)


def designed(values: dict[str, tuple[FieldType, str]], **surfaces: Surface) -> Widget:
    fields = [WidgetField(name, kind, value) for name, (kind, value) in values.items()]
    return Widget("118023148556686540", "Colossus", fields, surfaces=surfaces)


PLAYER = {
    "hero": (FieldType.IMAGE, URL),
    "player": (FieldType.TEXT, "player01"),
    "main": (FieldType.TEXT, "Fire Mage"),
    "rank_name": (FieldType.TEXT, ""),
    "played": (FieldType.DURATION, "390m"),
    "total_wins": (FieldType.NUMBER, "40"),
    "total_kills": (FieldType.NUMBER, "1050"),
}


def place(canvas: tk.Canvas, text: str) -> tuple[float, float]:
    item = next(i for i in items_of(canvas, "text") if option(canvas, i, "text") == text)
    left, top = canvas.coords(item)
    return left, top


# Labels and formats as Discord shows them, and never the names of the fields
def test_a_card_with_a_layout_looks_like_the_widget(canvas: tk.Canvas, images: ImageStore):
    widget = designed(PLAYER, widget_top=HERO, widget_bottom=STATS_GRID)

    WidgetCard(canvas, images).draw(widget, 0, 0)

    assert texts(canvas) == [
        "Colossus",
        "player01",
        "Main: Fire Mage",
        "Season 3",
        *("Unranked", "Season high"),
        *("6h 30m", "Time played"),
        "40",
        *("1.1K", "KOs"),
    ]


def test_the_stats_stand_in_three_columns_by_their_number(canvas: tk.Canvas, images: ImageStore):
    WidgetCard(canvas, images).draw(designed(PLAYER, widget_bottom=STATS_GRID), 0, 0)

    first, second, third, fourth = (
        place(canvas, text) for text in ("Unranked", "6h 30m", "40", "1.1K")
    )
    assert first[1] == second[1] == third[1] < fourth[1]
    assert first[0] < second[0] < third[0]
    assert fourth[0] == first[0]
    # The label is under its value
    assert place(canvas, "KOs")[0] == fourth[0]
    assert place(canvas, "KOs")[1] > fourth[1]


def test_a_card_asks_for_the_pictures_at_their_sizes(canvas: tk.Canvas, images: ImageStore):
    widget = designed(PLAYER, widget_top=HERO)
    widget.icon = "https://example.com/icon.png"

    WidgetCard(canvas, images).draw(widget, 0, 0)

    assert {source for source, *_ in images.wanted} == {
        URL,
        "https://example.com/icon.png",
        # An asset of the application, by its key
        ("118023148556686540", "badge"),
    }


@pytest.mark.parametrize(
    ("done", "whole", "share"),
    [("7", "14", 0.5), ("20", "14", 1.0), ("0", "14", 0.0), ("-3", "14", 0.0), ("7", "0", 0.0)],
)
def test_the_bar_of_a_goal_is_as_long_as_its_share(
    canvas: tk.Canvas, images: ImageStore, done: str, whole: str, share: float
):
    values = {
        "goal": (FieldType.TEXT, "Dune Messiah"),
        "cover": (FieldType.IMAGE, URL),
        "done": (FieldType.NUMBER, done),
        "all": (FieldType.NUMBER, whole),
    }

    WidgetCard(canvas, images).draw(designed(values, widget_bottom=GOAL), 0, 0)

    bars = [i for i in items_of(canvas, "polygon") if option(canvas, i, "fill") == TEXT]
    widths = [canvas.bbox(bar)[2] - canvas.bbox(bar)[0] for bar in bars]
    room = WIDTH - 2 * PADDING - SMALL_PICTURE - TILE_GAP
    assert widths == pytest.approx([share * room] if share else [], abs=3)
    assert texts(canvas)[-3:] == [f"{done}/{whole}", "Dune Messiah", "Chapter 9"]


# Discord writes 1157/100 there, and 1.2K in a statistic
def test_the_numbers_of_a_goal_are_exact_and_end_with_the_bar(
    canvas: tk.Canvas, images: ImageStore
):
    values = {
        "goal": (FieldType.TEXT, "Server costs " * 9),
        "done": (FieldType.NUMBER, "1157.0"),
        "all": (FieldType.NUMBER, "2500000"),
    }

    WidgetCard(canvas, images).draw(designed(values, widget_bottom=GOAL), 0, 0)

    numbers, name = (canvas.bbox(item) for item in items_of(canvas, "text")[-3:-1])
    assert texts(canvas)[-3] == "1157/2500000"
    assert numbers[1] == name[1]
    assert name[2] <= numbers[0]
    assert numbers[2] == pytest.approx(WIDTH - PADDING, abs=2)


def test_a_goal_without_its_numbers_says_what_is_missing(canvas: tk.Canvas, images: ImageStore):
    WidgetCard(canvas, images).draw(designed({}, widget_bottom=GOAL), 0, 0)

    assert texts(canvas) == ["Colossus", "No value yet", "No value yet", "Chapter 9"]


def test_the_large_picture_fills_the_right_end_of_the_top(canvas: tk.Canvas, images: ImageStore):
    picture = ImageTk.PhotoImage(Image.new("RGBA", HERO_SIZE), master=canvas)
    images.images[(URL, HERO_SIZE, FADED)] = picture

    WidgetCard(canvas, images).draw(designed(PLAYER, widget_top=HERO), 0, 0)

    [area] = [canvas.bbox(item) for item in items_of(canvas, "image")]
    card = canvas.bbox(items_of(canvas, "polygon")[0])
    # Inside the edge of the card, and as tall as the top
    assert area[2] == pytest.approx(WIDTH, abs=2)
    assert area[1] == pytest.approx(card[1], abs=2)
    assert area[3] == pytest.approx(card[3], abs=2)


@pytest.mark.parametrize(
    ("key", "caption"),
    [
        ("mini_profile", "Mini profile"),
        ("activity_accessory", "While playing"),
        ("add_widget_preview", "In the list of widgets to add"),
    ],
)
def test_the_small_places_are_drawn_below_with_their_names(
    canvas: tk.Canvas, images: ImageStore, key: str, caption: str
):
    small = Surface(
        "x",
        {
            "contained_image.image": field("hero", FieldType.IMAGE),
            "stat.text": field("player"),
            "stat.label": Slot(value="Player"),
        },
    )

    WidgetCard(canvas, images).draw(designed(PLAYER, **{"widget_top": HERO, key: small}), 0, 0)

    assert texts(canvas)[-3:] == [caption, "player01", "Player"]
    assert place(canvas, caption)[1] > place(canvas, "Season 3")[1]


def test_a_wrong_value_is_marked_where_the_widget_shows_it(canvas: tk.Canvas, images: ImageStore):
    values = PLAYER | {
        "hero": (FieldType.IMAGE, "nope"),
        "main": (FieldType.TEXT, ""),
        "total_wins": (FieldType.NUMBER, "1.5"),
    }
    widget = designed(values, widget_top=HERO, widget_bottom=STATS_GRID)

    WidgetCard(canvas, images).draw(widget, 0, 0)

    joined = [text.replace("\n", " ") for text in texts(canvas)]
    assert "Expected an image URL" in joined
    assert "No value yet" in joined
    # A wide font of the system leaves no room for the last word
    assert any(text.startswith("Expected a whole") for text in joined)
    assert "Main: Fire Mage" not in joined


def test_a_long_title_ends_before_the_picture(canvas: tk.Canvas, images: ImageStore):
    widget = designed(PLAYER | {"player": (FieldType.TEXT, "player " * 14)}, widget_top=HERO)

    WidgetCard(canvas, images).draw(widget, 0, 0)

    title = next(i for i in items_of(canvas, "text") if option(canvas, i, "text").endswith("…"))
    # It may run into the part of the picture that fades out
    assert canvas.bbox(title)[2] <= WIDTH - HERO_SIZE[0] + FADE


def test_a_picture_that_cannot_load_says_so(
    root: tk.Tk, canvas: tk.Canvas, images: ImageStore, monkeypatch: pytest.MonkeyPatch
):
    card = WidgetCard(canvas, images)
    cached(images, b"not an image")
    monkeypatch.setattr(images_module, "_open", lambda *_: 1 / 0)
    card.draw(designed(PLAYER, widget_top=HERO), 0, 0)
    settle(root, images)
    card.clear()

    card.draw(designed(PLAYER, widget_top=HERO), 0, 0)

    assert FAILED in [text.replace("\n", " ") for text in texts(canvas)]


def test_a_loaded_picture_takes_the_place_of_its_tile(
    root: tk.Tk, canvas: tk.Canvas, images: ImageStore
):
    cached(images, png())
    card = WidgetCard(canvas, images)
    before = card.draw(designed(PLAYER, widget_top=HERO), 0, 0)
    settle(root, images)
    card.clear()

    after = card.draw(designed(PLAYER, widget_top=HERO), 0, 0)

    assert len(image_items(canvas)) == 1
    assert after == before


def test_every_small_picture_is_drawn_once_it_is_there(
    root: tk.Tk, canvas: tk.Canvas, images: ImageStore
):
    cached(images, png())
    icons = Surface(
        "widget_bottom_stats",
        {
            "stat_1.value": field("player"),
            "stat_1.icon": field("hero", FieldType.IMAGE),
            # A layout file can hold any text as the name of an asset
            "stat_2.icon": Slot(Source.ASSET, FieldType.IMAGE, "https://["),
        },
    )
    card = WidgetCard(canvas, images)
    card.draw(designed(PLAYER, widget_bottom=icons), 0, 0)
    settle(root, images)
    card.clear()

    card.draw(designed(PLAYER, widget_bottom=icons), 0, 0)

    assert len(image_items(canvas)) == 1


def test_an_asset_with_a_broken_address_is_named_on_its_tile(canvas: tk.Canvas, images: ImageStore):
    top = Surface(
        "widget_top_hero", {"hero_image.image": Slot(Source.ASSET, FieldType.IMAGE, "https://[")}
    )

    WidgetCard(canvas, images).draw(designed({}, widget_top=top), 0, 0)

    assert texts(canvas)[0] == "Colossus"


def test_a_goal_without_a_bar_has_only_its_text(canvas: tk.Canvas, images: ImageStore):
    bottom = Surface("widget_bottom_progress", {"objective.name": Slot(value="Dune Messiah")})

    WidgetCard(canvas, images).draw(designed({}, widget_bottom=bottom), 0, 0)

    assert texts(canvas) == ["Colossus", "Dune Messiah"]


def test_a_layout_without_content_falls_back_to_the_list(canvas: tk.Canvas, images: ImageStore):
    widget = designed({"rank": (FieldType.TEXT, "Gold")}, widget_top=Surface("widget_top_hero"))

    WidgetCard(canvas, images).draw(widget, 0, 0)

    assert texts(canvas) == ["Colossus", "rank", "Gold"]


def test_a_long_text_wraps_and_ends_in_an_ellipsis(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
):
    WidgetCard(canvas, images).draw(one(FieldType.TEXT, LONG), 0, 0)

    lines = texts(canvas)[2].split("\n")
    measure = tkfont.nametofont(BODY, root=root).measure
    assert len(lines) == TEXT_LINES
    assert lines[-1].endswith(ELLIPSIS)
    assert all(measure(line) <= WIDTH - 2 * PADDING for line in lines)


def test_a_long_word_breaks_inside_the_card(root: tk.Tk, canvas: tk.Canvas, images: ImageStore):
    WidgetCard(canvas, images).draw(one(FieldType.TEXT, "x" * 500), 0, 0)

    lines = texts(canvas)[2].split("\n")
    measure = tkfont.nametofont(BODY, root=root).measure
    assert len(lines) == TEXT_LINES
    assert lines[-1].endswith(ELLIPSIS)
    assert all(measure(line) <= WIDTH - 2 * PADDING for line in lines)


def test_a_long_title_and_field_name_stay_on_one_line(canvas: tk.Canvas, images: ImageStore):
    widget = Widget("1", "A very long application name " * 4, [WidgetField("key " * 40, value="x")])

    WidgetCard(canvas, images).draw(widget, 0, 0)

    title, name, _ = texts(canvas)
    assert "\n" not in title + name
    assert title.endswith(ELLIPSIS)
    assert name.endswith(ELLIPSIS)


def test_spaces_and_line_breaks_collapse_like_on_a_web_page(
    canvas: tk.Canvas,
    images: ImageStore,
):
    WidgetCard(canvas, images).draw(one(FieldType.TEXT, "  Gold \n  rank  "), 0, 0)

    assert texts(canvas)[2] == "Gold rank"


def test_clear_removes_only_its_own_items(canvas: tk.Canvas, images: ImageStore):
    canvas.create_text(0, 0, text="presence")
    first, second = WidgetCard(canvas, images), WidgetCard(canvas, images)
    first.draw(Widget("1", "Stats"), 0, 0)
    second.draw(Widget("2", "Clock"), 0, 100)

    first.clear()

    assert canvas.find_withtag(first.tag) == ()
    assert texts(canvas) == ["presence", "Clock"]


def test_panel_draws_the_current_widgets(panel: PreviewPanel):
    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Stats", "level", "42"]


def test_panel_redraws_on_every_notify(panel: PreviewPanel, state: AppState):
    state.current.widgets[0].fields[0].value = "43"
    state.current.widgets.append(Widget("2", "Clock"))

    state.notify()

    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Stats", "level", "43", "Clock"]


def test_panel_reuses_its_cards_across_redraws(panel: PreviewPanel, state: AppState):
    tags = [card.tag for card in panel.cards]
    state.current.widgets.append(Widget("2", "Clock"))
    state.notify()
    state.current.widgets.pop()

    state.notify()

    assert [card.tag for card in panel.cards][:1] == tags
    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Stats", "level", "42"]


def test_typing_fast_never_leaves_items_behind(panel: PreviewPanel, state: AppState):
    field = state.current.widgets[0].fields[0]
    state.notify()
    drawn = len(panel.canvas.find_all())

    for value in ["4", "42", "421", "4210", "lots", "", "7"]:
        field.value = value
        state.notify()

    field.value = "42"
    state.notify()

    assert len(panel.canvas.find_all()) == drawn


def test_panel_says_when_a_favourite_has_no_widgets(panel: PreviewPanel, state: AppState):
    state.current.widgets = []
    state.notify()

    assert texts(panel.canvas, BESIDE_PRESENCE) == [EMPTY]

    state.current.widgets = [Widget("2", "Clock")]
    state.notify()

    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Clock"]


def test_panel_previews_the_hovered_favourite_until_the_hover_ends(
    panel: PreviewPanel,
    state: AppState,
):
    state.set_hovered(Favourite(widgets=[Widget("2", "Clock")]))

    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Clock"]

    state.set_hovered(None)

    assert texts(panel.canvas, BESIDE_PRESENCE) == ["Stats", "level", "42"]


def test_panel_draws_the_presence_above_the_widgets(panel: PreviewPanel, state: AppState):
    state.current.widgets.append(Widget("2", "Clock"))
    state.notify()

    presence, *widgets = [
        panel.canvas.bbox(tag) for tag in (panel.presence.tag, *(card.tag for card in panel.cards))
    ]
    shown = set(texts(panel.canvas, panel.presence.tag))
    assert {"Watching Studio", "Writing tests"} <= shown
    assert presence[1] == pytest.approx(MARGIN, abs=2)
    assert presence[3] < widgets[0][1] < widgets[0][3] < widgets[1][1]
    assert panel.widgets_top == pytest.approx(widgets[0][1], abs=2)


def test_panel_draws_the_presence_above_the_note_about_no_widgets(
    panel: PreviewPanel,
    state: AppState,
):
    state.current.widgets = []
    state.notify()

    bottom = panel.canvas.bbox(panel.presence.tag)[3]
    assert bottom < panel.widgets_top <= panel.canvas.bbox("widgets-empty")[1]


def test_panel_redraws_the_presence_on_every_notify(panel: PreviewPanel, state: AppState):
    state.current.presence = Presence(name="Factorio")

    state.notify()

    assert texts(panel.canvas, panel.presence.tag) == ["Playing", "Factorio"]


def test_panel_previews_the_hovered_presence_until_the_hover_ends(
    panel: PreviewPanel,
    state: AppState,
):
    before = texts(panel.canvas, panel.presence.tag)

    state.set_hovered(Favourite(presence=Presence(name="Factorio")))

    assert texts(panel.canvas, panel.presence.tag) == ["Playing", "Factorio"]

    state.set_hovered(None)

    assert texts(panel.canvas, panel.presence.tag) == before


def test_panel_counts_the_elapsed_time_from_the_clock(
    panel: PreviewPanel,
    state: AppState,
    mocker: MockerFixture,
):
    mocker.patch.object(panel_module, "time").time.return_value = 1_700_000_065.9
    state.current.presence = Presence(
        name="Factorio", timestamps=Timestamps(TimestampMode.CUSTOM, start=1_700_000_000)
    )

    state.notify()

    assert texts(panel.canvas, panel.presence.tag)[-1] == "1:05"


def test_panel_unsubscribes_when_destroyed(root: tk.Tk, state: AppState, mocker: MockerFixture):
    panel = PreviewPanel(root, state)
    refresh = mocker.spy(panel, "refresh")
    panel.build()

    panel.destroy()
    state.notify()

    assert refresh.call_count == 1


def test_the_scroll_region_covers_every_card(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
):
    state.current.widgets = [STATS] * 6
    state.notify()
    root.update()

    region = [int(float(value)) for value in str(panel.canvas.cget("scrollregion")).split()]
    assert region[3] == panel.height
    panel.canvas.delete("drawing-board")
    assert region[3] >= panel.canvas.bbox("all")[3] + MARGIN - 2


def test_the_scroll_region_covers_the_presence_and_the_widgets(
    panel: PreviewPanel,
    state: AppState,
):
    state.current.widgets = []
    state.current.presence = Presence(name="Factorio")
    state.notify()
    short = panel.height
    state.current.presence.details = "Building a base"
    state.notify()
    taller = panel.height
    state.current.widgets = [STATS] * 6
    state.notify()

    left, top, right, bottom = [
        int(float(value)) for value in str(panel.canvas.cget("scrollregion")).split()
    ]
    assert short < taller < panel.height == bottom
    assert (left, top) == (0, 0)

    for tag in (panel.presence.tag, *(card.tag for card in panel.cards)):
        box = panel.canvas.bbox(tag)
        assert left < box[0] < box[2] < right
        assert top < box[1] < box[3] < bottom


def test_the_wheel_scrolls_a_long_preview(root: tk.Tk, panel: PreviewPanel, state: AppState):
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    state.current.widgets = [STATS] * 6
    state.notify()
    root.update()

    panel.canvas.event_generate("<MouseWheel>", delta=-120, x=10, y=10)
    panel.canvas.event_generate("<MouseWheel>", delta=-120, x=10, y=10)
    down = panel.canvas.yview()[0]
    panel.canvas.event_generate("<MouseWheel>", delta=120, x=10, y=10)

    assert down > 0
    assert 0 < panel.canvas.yview()[0] < down

    if str(panel.tk.call("tk", "windowingsystem")) == "x11":
        before = panel.canvas.yview()[0]
        panel.canvas.event_generate("<Button-5>", x=10, y=10)
        further = panel.canvas.yview()[0]
        panel.canvas.event_generate("<Button-4>", x=10, y=10)

        assert further > before
        assert panel.canvas.yview()[0] < further


def test_the_wheel_leaves_a_short_preview_alone(root: tk.Tk, panel: PreviewPanel):
    panel.pack(fill="both", expand=True)
    root.geometry("360x600")
    root.deiconify()
    root.update()

    panel.canvas.event_generate("<MouseWheel>", delta=-120, x=10, y=10)
    if str(panel.tk.call("tk", "windowingsystem")) == "x11":
        panel.canvas.event_generate("<Button-5>", x=10, y=10)

    assert panel.canvas.yview()[0] == 0


def test_the_scrollbar_shows_only_while_there_is_more_to_see(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
):
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    root.update()
    short = panel.scrollbar.cget("style")
    state.current.widgets = [STATS] * 6
    state.notify()
    root.update()

    assert (short, panel.scrollbar.cget("style")) == (
        "Idle.Vertical.TScrollbar",
        "Vertical.TScrollbar",
    )


@pytest.mark.parametrize("section", list(Section))
def test_show_scrolls_to_the_part_the_open_tab_edits(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    section: Section,
):
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    state.current.widgets = [STATS] * 6
    state.notify()
    root.update()
    panel.canvas.yview_moveto(1)

    panel.show(section)

    parts = {Section.WIDGETS: panel.cards[0].tag, Section.PROFILE: panel.profile.tag}
    part = parts.get(section, panel.presence.tag)
    above = panel.canvas.bbox(part)[1] - panel.canvas.canvasy(0)
    assert panel.section is section
    assert 0 <= above <= MARGIN + SCROLL_STEP / 2
    assert (panel.canvas.yview()[0] == 0) is (section is not Section.WIDGETS)


def test_the_widget_in_view_stays_put_when_the_height_of_the_presence_changes(
    root: tk.Tk, panel: PreviewPanel, state: AppState
):
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    widgets = [STATS] * 8
    state.set_current(Favourite(presence=Presence(name="Small"), widgets=widgets))
    root.update()
    panel.show(Section.WIDGETS)
    small = panel.widgets_top
    panel.canvas.yview_moveto(panel.canvas.bbox(panel.cards[4].tag)[1] / panel.height)
    place = panel.canvas.canvasy(0)
    buttons = [Button("A", "https://example.com"), Button("B", "https://example.com")]

    def above() -> float:
        return panel.canvas.bbox(panel.cards[4].tag)[1] - panel.canvas.canvasy(0)

    shown = above()

    for details in ("Details", "Other details", "Third"):
        big = Presence(name="Big", details=details, state="State", buttons=buttons)
        state.set_hovered(Favourite(presence=big, widgets=widgets))
        assert panel.widgets_top > small + SCROLL_STEP
        assert abs(above() - shown) <= SCROLL_STEP / 2

        state.set_hovered(None)
        assert panel.widgets_top == small
        assert panel.canvas.canvasy(0) == place


@pytest.mark.parametrize("section", [Section.RPC, Section.WIDGETS])
def test_an_ordinary_redraw_keeps_the_place_scrolled_to(
    root: tk.Tk, panel: PreviewPanel, state: AppState, section: Section
):
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    state.current.widgets = [STATS] * 6
    state.notify()
    root.update()
    panel.show(section)
    panel.canvas.yview_scroll(5, "units")
    place = panel.canvas.canvasy(0)

    state.notify()

    assert place > 0
    assert panel.canvas.canvasy(0) == place


@pytest.fixture
def long_panel(root: tk.Tk, panel: PreviewPanel, state: AppState) -> PreviewPanel:
    theme.apply(root, "dark")
    panel.pack(fill="both", expand=True)
    root.geometry("360x300")
    root.deiconify()
    state.current.widgets = [Widget("1", f"App {i}", STATS.fields) for i in range(8)]
    state.notify()
    root.update()
    panel.show(Section.WIDGETS)
    return panel


def outlined(panel: PreviewPanel) -> list[int]:
    accent = theme.palette(theme.current(panel))["accent"]
    return [
        index
        for index, card in enumerate(panel.cards)
        for item in items_of(panel.canvas, "polygon", card.tag)
        if option(panel.canvas, item, "outline") == accent
    ]


def in_view(panel: PreviewPanel, index: int) -> bool:
    _, top, _, bottom = panel.canvas.bbox(panel.cards[index].tag)
    start = panel.canvas.canvasy(0)
    return start <= top and bottom <= start + panel.canvas.winfo_height()


def test_a_selected_widget_is_outlined_only_while_the_widgets_tab_is_open(
    long_panel: PreviewPanel,
):
    long_panel.select_widget(4)
    long_panel.show(Section.RPC)

    assert outlined(long_panel) == []

    long_panel.show(Section.WIDGETS)

    assert outlined(long_panel) == [4]


@pytest.mark.parametrize("index", [0, 4, 7])
@pytest.mark.parametrize("start", [0, 1])
def test_a_selected_widget_is_outlined_and_scrolled_into_view(
    long_panel: PreviewPanel, index: int, start: int
):
    long_panel.canvas.yview_moveto(start)

    long_panel.select_widget(index)

    assert outlined(long_panel) == [index]
    assert in_view(long_panel, index)


def test_selecting_a_widget_already_in_view_does_not_scroll(long_panel: PreviewPanel):
    long_panel.select_widget(4)
    place = long_panel.canvas.canvasy(0)

    long_panel.select_widget(4)

    assert long_panel.canvas.canvasy(0) == place


def test_a_selected_card_taller_than_the_view_shows_its_top(
    long_panel: PreviewPanel, state: AppState
):
    state.current.widgets[4] = Widget("1", "Tall", STATS.fields * 4)
    state.notify()

    long_panel.select_widget(4)

    top = long_panel.canvas.bbox(long_panel.cards[4].tag)[1] - long_panel.canvas.canvasy(0)
    assert 0 <= top <= MARGIN + SCROLL_STEP / 2


def test_typing_keeps_the_outline_and_the_place_scrolled_to(
    long_panel: PreviewPanel, state: AppState
):
    long_panel.select_widget(7)
    long_panel.canvas.yview_moveto(0)
    place = long_panel.canvas.canvasy(0)

    for value in ["1", "12", "lots"]:
        state.current.widgets[7] = one(FieldType.NUMBER, value)
        state.notify()

        assert outlined(long_panel) == [7]
        assert long_panel.canvas.canvasy(0) == place


def test_selecting_nothing_removes_the_outline_without_scrolling(long_panel: PreviewPanel):
    long_panel.select_widget(7)
    place = long_panel.canvas.canvasy(0)

    long_panel.select_widget(None)

    assert outlined(long_panel) == []
    assert long_panel.canvas.canvasy(0) == place


@pytest.mark.parametrize("index", [-1, 8])
def test_an_index_without_a_card_outlines_nothing(long_panel: PreviewPanel, index: int):
    place = long_panel.canvas.canvasy(0)

    long_panel.select_widget(index)

    assert outlined(long_panel) == []
    assert long_panel.canvas.canvasy(0) == place


def test_a_widget_selected_before_it_is_drawn_is_shown_once_drawn(
    long_panel: PreviewPanel, state: AppState
):
    long_panel.select_widget(8)
    state.current.widgets.append(STATS)

    state.notify()

    assert outlined(long_panel) == [8]
    assert in_view(long_panel, 8)


def test_removing_the_selected_last_widget_outlines_no_other(
    long_panel: PreviewPanel, state: AppState
):
    long_panel.select_widget(7)
    state.current.widgets.pop()

    state.notify()

    assert outlined(long_panel) == []


def test_a_hovered_favourite_has_no_outline_until_the_hover_ends(
    long_panel: PreviewPanel, state: AppState
):
    long_panel.select_widget(1)
    state.set_hovered(Favourite(widgets=[STATS] * 8))
    hovered = outlined(long_panel)
    long_panel.select_widget(7)
    hovered += outlined(long_panel)

    state.set_hovered(None)

    assert hovered == []
    assert outlined(long_panel) == [7]
    assert in_view(long_panel, 7)


def test_a_selection_scrolls_only_once_the_widgets_tab_is_open(long_panel: PreviewPanel):
    long_panel.show(Section.RPC)

    long_panel.select_widget(7)
    place = long_panel.canvas.canvasy(0)
    long_panel.show(Section.WIDGETS)

    assert place == 0
    assert in_view(long_panel, 7)


def test_the_outline_survives_a_theme_switch(root: tk.Tk, long_panel: PreviewPanel):
    long_panel.select_widget(4)
    place = long_panel.canvas.canvasy(0)

    for name in ("light", "dark"):
        theme.apply(root, name)
        root.update()

        assert outlined(long_panel) == [4]
        assert long_panel.canvas.canvasy(0) == place

    long_panel.select_widget(None)
    theme.apply(root, "light")
    root.update()

    assert (LIGHT[CARD], LIGHT_EDGE) in looks(long_panel.canvas)
    assert outlined(long_panel) == []


def test_cards_stay_centred_when_the_pane_is_wider(root: tk.Tk, panel: PreviewPanel):
    panel.pack(fill="both", expand=True)
    root.geometry("700x400")
    root.deiconify()
    root.update()

    left, _, right, _ = panel.canvas.bbox(panel.cards[0].tag)

    assert abs(left - (panel.canvas.winfo_width() - right)) <= 2


def test_card_draws_the_image_once_it_has_downloaded(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
    web: FakeWeb,
):
    web.routes[URL] = png()
    card = WidgetCard(canvas, images)
    card.draw(ART, 0, 0)
    tile = texts(canvas)

    settle(root, images)
    card.clear()
    card.draw(ART, 0, 0)

    assert tile == ["Art", "cover", "cdn.example.com", LOADING]
    assert texts(canvas) == ["Art", "cover"]
    assert len(image_items(canvas)) == 1


def test_a_failed_download_says_so_and_waits_before_trying_again(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
    web: FakeWeb,
    changes: list[None],
):
    card = WidgetCard(canvas, images)
    card.draw(ART, 0, 0)

    settle(root, images)
    card.clear()
    card.draw(ART, 0, 0)
    settle(root, images)

    assert texts(canvas) == ["Art", "cover", "cdn.example.com", FAILED]
    assert image_items(canvas) == []
    assert web.calls == [URL]
    assert changes == [None]


def test_a_failed_image_is_tried_again_after_a_while(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    card = WidgetCard(canvas, images)
    card.draw(ART, 0, 0)
    settle(root, images)
    monkeypatch.setattr(images_module, "RETRY_S", 0)
    web.routes[URL] = png()

    card.clear()
    card.draw(ART, 0, 0)
    settle(root, images)
    card.clear()
    card.draw(ART, 0, 0)

    assert web.calls == [URL, URL]
    assert len(image_items(canvas)) == 1


def test_a_load_that_never_ends_is_given_up(
    root: tk.Tk,
    images: ImageStore,
    changes: list[None],
    monkeypatch: pytest.MonkeyPatch,
):
    release = threading.Event()

    def hang(*_: object) -> Image.Image:
        release.wait(5)
        return Image.new("RGBA", (48, 48))

    monkeypatch.setattr(images_module, "_rounded", hang)
    monkeypatch.setattr(images_module, "GIVE_UP_S", 0.1)

    images.rounded(URL, 48, 8)
    settle(root, images)
    release.set()
    time.sleep(0.05)
    root.update()
    time.sleep(0.1)
    root.update()

    assert images.has_failed(URL, 48, 8)
    assert images.rounded(URL, 48, 8) is None
    assert changes == [None]


def test_loads_share_a_few_workers_and_closing_ends_them(
    root: tk.Tk, images: ImageStore, monkeypatch: pytest.MonkeyPatch
):
    release = threading.Event()
    started: list[threading.Thread] = []

    def hang(_cache: object, _source: object, size: int, _radius: int) -> Image.Image:
        started.append(threading.current_thread())
        release.wait(5)
        return Image.new("RGBA", (size, size))

    monkeypatch.setattr(images_module, "_rounded", hang)

    for index in range(3 * images_module.WORKERS):
        images.rounded(f"https://example.com/{index}.png", 48, 8)

    deadline = time.monotonic() + 5

    while images.timer is not None or len(started) < images_module.WORKERS:
        assert time.monotonic() < deadline, "the loads never started"
        root.update()
        time.sleep(0.01)

    time.sleep(0.1)
    assert len(set(started)) == len(started) == images_module.WORKERS

    images.close()
    release.set()

    for thread in started:
        thread.join(5)

    assert not any(thread.is_alive() for thread in started)
    assert len(started) == images_module.WORKERS


def test_idle_workers_end(root: tk.Tk, canvas: tk.Canvas, images: ImageStore, web: FakeWeb):
    web.routes[URL] = png()

    WidgetCard(canvas, images).draw(ART, 0, 0)
    settle(root, images)
    web.threads[0].join(5)

    assert not web.threads[0].is_alive()
    assert images.workers == 0


def test_typing_a_url_downloads_nothing_invalid_or_unchanged(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
    web: FakeWeb,
):
    card = WidgetCard(canvas, images)

    for value in ["h", "https://", "https://[", "cdn.example.com/a.png", URL, URL, f" {URL} "]:
        card.clear()
        card.draw(Widget("1", "Art", [WidgetField("cover", FieldType.IMAGE, value)]), 0, 0)

    settle(root, images)

    assert web.calls == [URL]


def test_typing_a_url_fetches_only_where_the_typing_stops(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
):
    typed = f"{URL}?size=1024"
    field = WidgetField("cover", FieldType.IMAGE)
    state.current.widgets = [Widget("1", "Art", [field])]

    for end in range(len("https://c"), len(typed) + 1):
        field.value = typed[:end]
        state.notify()

    settle(root, panel.images)

    assert web.calls == [typed]


def test_downloads_and_decoding_never_run_on_the_tk_thread(
    root: tk.Tk,
    canvas: tk.Canvas,
    images: ImageStore,
    web: FakeWeb,
    mocker: MockerFixture,
):
    web.routes[URL] = png()
    decoders: list[threading.Thread] = []
    real_open = Image.open

    def recording_open(path: Path, formats: tuple[str, ...]) -> Image.Image:
        decoders.append(threading.current_thread())
        return real_open(path, formats=formats)

    mocker.patch.object(Image, "open", recording_open)

    WidgetCard(canvas, images).draw(ART, 0, 0)
    settle(root, images)

    assert web.threads
    assert decoders
    assert threading.main_thread() not in web.threads + decoders


def test_panel_redraws_when_an_image_arrives(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
):
    web.routes[URL] = png()
    state.current.widgets = [ART]
    state.notify()

    settle(root, panel.images)

    assert len(card_images(panel)) == 1


def test_panel_redraws_when_an_image_fails(root: tk.Tk, panel: PreviewPanel, state: AppState):
    state.current.widgets = [ART]
    state.notify()

    settle(root, panel.images)

    assert FAILED in texts(panel.canvas, BESIDE_PRESENCE)


def test_hovering_away_and_back_keeps_the_loaded_images(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
):
    web.routes[URL] = png()
    state.current.widgets = [Widget("1", "Art", [WidgetField("cover", FieldType.IMAGE, URL)])]
    state.notify()
    settle(root, panel.images)

    state.set_hovered(Favourite(name="Other"))
    state.set_hovered(None)

    assert list(panel.images.images) == [(URL, TILE_HEIGHT, RADIUS)]
    assert len(card_images(panel)) == 1


def test_the_panel_drops_the_oldest_images_past_the_cap(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(images_module, "KEEP", 1)
    web.routes[URL] = png()
    web.routes[f"{URL}?v=2"] = png()
    field = WidgetField("cover", FieldType.IMAGE, URL)
    state.current.widgets = [Widget("1", "Art", [field])]
    state.notify()
    settle(root, panel.images)

    field.value = f"{URL}?v=2"
    state.notify()
    settle(root, panel.images)

    assert list(panel.images.images) == [(f"{URL}?v=2", TILE_HEIGHT, RADIUS)]


def test_the_panel_keeps_the_images_of_the_presence_past_the_cap(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(images_module, "KEEP", 0)
    web.routes[URL] = png()
    state.current.presence = Presence(large_image=Asset(URL))
    state.current.widgets = [ART]
    state.notify()
    settle(root, panel.images)

    state.notify()

    assert set(panel.images.images) == {(URL, LARGE, RADIUS), (URL, TILE_HEIGHT, RADIUS)}
    assert len(items_of(panel.canvas, "image", panel.presence.tag)) == 1
    assert len(items_of(panel.canvas, "image", panel.cards[0].tag)) == 1


def test_closing_stops_every_timer_and_frees_the_images(
    root: tk.Tk,
    panel: PreviewPanel,
    state: AppState,
    web: FakeWeb,
):
    web.routes[URL] = png()
    field = WidgetField("cover", FieldType.IMAGE, URL)
    state.current.widgets = [Widget("1", "Art", [field])]
    state.notify()
    settle(root, panel.images)
    field.value = f"{URL}?2"
    state.notify()
    images = panel.images

    panel.destroy()
    images.rounded(f"{URL}?3", TILE_HEIGHT, RADIUS)

    assert (images.timer, images.poller) == (None, None)
    assert images.images == {}
    assert images.closed


def test_rounded_reads_the_cache_and_reuses_each_size(
    root: tk.Tk,
    images: ImageStore,
    web: FakeWeb,
):
    cached(images, png(80, 40))

    assert images.rounded(URL, 48, 8) is None
    assert images.rounded(URL, 32, 16) is None
    settle(root, images)
    image = images.rounded(URL, 48, 8)

    assert image is not None
    assert (image.width(), image.height()) == (48, 48)
    assert images.rounded(URL, 48, 8) is image
    assert images.rounded(URL, 32, 16) not in (None, image)
    assert transparent(root, image, 0, 0)
    assert not transparent(root, image, 24, 24)
    assert web.calls == []


# Discord cuts the bottom of a tall picture, and lets the text run into its left edge
def test_a_faded_picture_keeps_its_top_and_fades_to_the_left(root: tk.Tk, images: ImageStore):
    photo = Image.new("RGB", (100, 300), "blue")
    photo.paste((255, 0, 0), (0, 0, 100, 90))
    file = io.BytesIO()
    photo.save(file, "PNG")
    cached(images, file.getvalue())

    mask = images_module.fade((100, 80))
    images.rounded(URL, (100, 80), FADED)
    settle(root, images)
    image = images.rounded(URL, (100, 80), FADED)

    assert image is not None
    assert (image.width(), image.height()) == (100, 80)
    assert colour(root, image, 99, 79) == (255, 0, 0)
    opacity = [cast("int", mask.getpixel((x, 40))) for x in (0, FADE // 2, 99)]
    assert opacity == pytest.approx([0, 128, 255], abs=10)


def test_a_one_pixel_image_fills_the_tile(root: tk.Tk, images: ImageStore):
    cached(images, png(1, 1))

    images.rounded(URL, 48, 8)
    settle(root, images)
    image = images.rounded(URL, 48, 8)

    assert image is not None
    assert (image.width(), image.height()) == (48, 48)
    assert colour(root, image, 24, 24) == (255, 0, 0)


def test_a_photo_is_turned_the_way_its_exif_says(root: tk.Tk, images: ImageStore):
    photo = Image.new("RGB", (40, 20), "blue")
    photo.paste((255, 0, 0), (0, 0, 20, 20))
    exif = Image.Exif()
    exif[0x0112] = 6
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", exif=exif.tobytes(), quality=95)
    cached(images, buffer.getvalue())

    images.rounded(URL, 48, 8)
    settle(root, images)
    image = images.rounded(URL, 48, 8)

    assert image is not None
    red, _, blue = colour(root, image, 40, 8)
    assert red > blue


@pytest.mark.parametrize(
    "data",
    [
        b"not an image",
        png()[:40],
        png(5, 5),
        b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        b"<!doctype html><title>Sign in</title>",
    ],
    ids=["junk", "cut", "huge", "svg", "html"],
)
def test_a_broken_or_huge_image_falls_back_without_downloading_again(
    root: tk.Tk,
    images: ImageStore,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
    data: bytes,
):
    monkeypatch.setattr(images_module, "MAX_PIXELS", 16)
    path = cached(images, data)

    assert images.rounded(URL, 48, 8) is None
    settle(root, images)
    assert images.rounded(URL, 48, 8) is None
    assert images.has_failed(URL, 48, 8)
    assert not path.exists()
    assert web.calls == []


def test_an_eps_file_is_refused_without_running_ghostscript(
    root: tk.Tk,
    images: ImageStore,
    mocker: MockerFixture,
):
    ghostscript = mocker.patch.object(EpsImagePlugin, "Ghostscript")
    cached(images, b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n%%EOF\n")

    images.rounded(URL, 48, 8)
    settle(root, images)

    assert images.rounded(URL, 48, 8) is None
    ghostscript.assert_not_called()


def looks(canvas: tk.Canvas) -> list[tuple[str, str]]:
    return [
        (option(canvas, item, "fill"), option(canvas, item, "outline"))
        for item in items_of(canvas, "polygon")
    ]


def test_a_theme_switch_recolours_open_cards_in_place(
    root: tk.Tk, panel: PreviewPanel, state: AppState, web: FakeWeb
):
    root.deiconify()
    panel.pack(fill="both", expand=True)
    web.routes[URL] = png()
    state.current.widgets = [STATS] * 6
    state.notify()
    settle(root, panel.images)
    theme.apply(root, "dark")
    root.update()
    panel.show(Section.WIDGETS)
    canvas = panel.canvas
    items, view, dark = canvas.find_all(), canvas.yview(), looks(canvas)
    calls = list(web.calls)

    theme.apply(root, "light")
    root.update()

    assert (LIGHT[CARD], LIGHT_EDGE) in looks(canvas)
    assert not {fill for fill, _ in looks(canvas)} & LIGHT.keys()
    assert fill_of(canvas, "Gold") == LIGHT[TEXT]
    assert (canvas.find_all(), canvas.yview(), web.calls) == (items, view, calls)

    theme.apply(root, "dark")
    root.update()

    assert looks(canvas) == dark
    assert fill_of(canvas, "Gold") == TEXT
    assert (canvas.find_all(), canvas.yview(), web.calls) == (items, view, calls)


def test_cards_hidden_during_a_theme_switch_have_the_new_colours_once_shown(
    root: tk.Tk, panel: PreviewPanel
):
    theme.apply(root, "light")
    root.deiconify()
    panel.pack()
    root.update()

    assert looks(panel.canvas)[0] == (LIGHT[CARD], LIGHT_EDGE)


@pytest.mark.parametrize("surface", [CARD, TILE])
@pytest.mark.parametrize("ink", [TEXT, MUTED, ERROR])
def test_light_card_text_is_readable(ink: str, surface: str):
    assert contrast(LIGHT[ink], LIGHT[surface]) >= 4.5


def test_the_empty_note_is_readable_on_the_light_window():
    assert contrast(LIGHT[MUTED], theme.palette("light")["background"]) >= 4.5
