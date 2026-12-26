import tkinter as tk
from dataclasses import replace

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.rail import CORNERS, CUT, Rail, RailItem, initials
from discord_profile_studio.gui.components.scrollable import STEP
from tests.conftest import Clock, frames

OFF_SCREEN = "+-10000+-10000"
PAGES = [
    RailItem("app", "Application", "Hollow Tides", "application"),
    RailItem("text", "Text", "No lines", "text"),
    RailItem("time", "Time", "Not shown", "time"),
]
MANY = [RailItem(str(n), f"Widget {n}", f"{n} values") for n in range(30)]


@pytest.fixture
def opened() -> list[str]:
    return []


@pytest.fixture
def rail(root: tk.Tk, opened: list[str]) -> Rail:
    theme.apply(root, "dark")
    root.deiconify()
    root.geometry(f"204x400{OFF_SCREEN}")
    rail = Rail(root, opened.append)
    rail.build()
    rail.pack(fill="both", expand=True)
    rail.set_items(PAGES)
    root.update()
    return rail


def row_y(rail: Rail, key: str) -> int:
    index = [item.key for item in rail.items].index(key)
    return int(rail.tops[index] + 20 - rail.canvas.canvasy(0))


def click(rail: Rail, key: str) -> None:
    y = row_y(rail, key)
    rail.canvas.event_generate("<ButtonPress-1>", x=40, y=y)
    rail.canvas.event_generate("<ButtonRelease-1>", x=40, y=y)
    rail.update()


def focus(rail: Rail) -> None:
    rail.canvas.event_generate("<FocusIn>")
    rail.update()


# Key events need the real focus, which a test window may not get
def press(rail: Rail, *keys: str) -> None:
    for key in keys:
        script = rail.canvas.bind(key)
        assert script
        rail.canvas.tk.call("bind", str(rail.canvas), "<<Press>>", script)
        rail.canvas.event_generate("<<Press>>")
        rail.update()


def texts(rail: Rail, tag: str = "all") -> dict[str, str]:
    canvas = rail.canvas
    found = [i for i in canvas.find_withtag(tag) if canvas.type(i) == "text"]
    return {canvas.itemcget(i, "text"): canvas.itemcget(i, "fill") for i in found}


@pytest.mark.parametrize("name", list(icons.ICONS))
def test_every_icon_is_drawn_inside_its_square(name: str):
    image = icons.draw(name, 22, "#5865f2")

    assert image.size == (22, 22)
    box = image.getchannel("A").getbbox()
    assert box is not None
    assert max(box[2] - box[0], box[3] - box[1]) >= 10
    assert (0x58, 0x65, 0xF2, 255) in [colour for _, colour in image.getcolors(999) or []]


@pytest.mark.parametrize(
    ("title", "expected"),
    [("Hollow Tides", "HT"), ("kamil", "K"), ("The Salt Road", "TS"), ("  ", "?")],
)
def test_initials_come_from_the_first_two_words(title: str, expected: str):
    assert initials(title) == expected


@pytest.mark.gui
def test_a_click_opens_the_item(rail: Rail, opened: list[str]):
    click(rail, "text")

    assert rail.selected == "text"
    assert opened == ["text"]


@pytest.mark.gui
def test_a_press_dragged_to_another_row_opens_nothing(rail: Rail, opened: list[str]):
    rail.canvas.event_generate("<ButtonPress-1>", x=40, y=row_y(rail, "text"))
    rail.canvas.event_generate("<ButtonRelease-1>", x=40, y=row_y(rail, "time"))

    assert rail.selected is None
    assert opened == []


@pytest.mark.gui
def test_the_arrows_move_without_opening_until_a_key_opens(rail: Rail, opened: list[str]):
    rail.select("app")
    focus(rail)

    press(rail, "<Down>", "<Down>", "<Down>", "<Up>")
    assert (rail.selected, rail.cursor, opened) == ("app", "text", [])

    press(rail, "<Return>")
    press(rail, "<Down>", "<space>")
    assert rail.selected == "time"
    assert opened == ["text", "time"]


@pytest.mark.gui
def test_only_keyboard_focus_is_outlined(rail: Rail):
    rail.select("app")
    before = len(rail.canvas.find_withtag("row0"))

    focus(rail)
    assert len(rail.canvas.find_withtag("row0")) == before + 1

    click(rail, "app")
    assert len(rail.canvas.find_withtag("row0")) == before

    press(rail, "<Down>", "<Up>")
    assert len(rail.canvas.find_withtag("row0")) == before + 1


@pytest.mark.gui
def test_select_does_not_call_back(rail: Rail, opened: list[str]):
    rail.select("time")

    assert rail.selected == "time"
    assert opened == []


@pytest.mark.gui
def test_selecting_an_unknown_key_is_an_error(rail: Rail):
    with pytest.raises(ValueError, match="not in list"):
        rail.select("missing")


@pytest.mark.gui
def test_changed_items_keep_the_focus_the_selection_and_the_other_rows(rail: Rail):
    rail.select("app")
    focus(rail)
    press(rail, "<Down>")
    untouched = rail.canvas.find_withtag("row0")

    rail.set_items([PAGES[0], replace(PAGES[1], summary="In a party"), PAGES[2]])

    assert rail.focused
    assert (rail.selected, rail.cursor) == ("app", "text")
    assert rail.canvas.find_withtag("row0") == untouched
    assert "In a party" in texts(rail, "row1")


@pytest.mark.gui
def test_removing_the_selected_item_clears_the_selection(rail: Rail, opened: list[str]):
    rail.select("time")

    rail.set_items(PAGES[:2])
    assert rail.selected is None
    assert rail.cursor == "text"

    rail.set_items([])
    press(rail, "<Down>", "<Return>")
    assert rail.cursor is None
    assert opened == []


@pytest.mark.gui
def test_each_group_has_one_heading(rail: Rail):
    rail.set_items(
        [
            RailItem("a", "kamil", group="Accounts"),
            RailItem("b", "mira", group="Accounts"),
            RailItem("+", "Sign in", add=True),
            RailItem("c", "Hollow Tides", group="Widget bots"),
        ]
    )

    canvas = rail.canvas
    shown = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
    assert shown.count("Accounts") == 1
    assert shown.count("Widget bots") == 1
    assert rail.tops[3] - rail.tops[2] > rail.tops[1] - rail.tops[0]


@pytest.mark.gui
def test_a_problem_shows_in_the_error_colour(rail: Rail):
    assert texts(rail)["No lines"] == theme.DARK["muted"]

    rail.set_items([PAGES[0], replace(PAGES[1], problem=True), PAGES[2]])

    assert texts(rail)["No lines"] == theme.DARK["error"]


@pytest.mark.gui
def test_a_locked_rail_opens_nothing(rail: Rail, opened: list[str]):
    rail.select("app")
    rail.lock(locked=True)

    click(rail, "text")
    press(rail, "<Down>", "<Return>")
    assert (rail.selected, opened) == ("app", [])
    assert texts(rail)["Text"] == theme.DARK["disabled"]

    rail.lock(locked=False)
    click(rail, "text")
    assert opened == ["text"]


@pytest.mark.gui
def test_a_theme_switch_recolours_the_rail(root: tk.Tk, rail: Rail):
    rail.select("text")

    theme.apply(root, "light")
    root.update()

    assert rail.canvas.cget("background") == theme.LIGHT["rail"]
    assert texts(rail)["Text"] == theme.LIGHT["text"]
    assert rail.selected == "text"


@pytest.mark.gui
def test_long_text_is_shortened_and_the_tip_shows_all_of_it(rail: Rail):
    name = "The Extraordinarily Long Name Of A Widget"
    rail.set_items([RailItem("long", name, "2 values"), PAGES[1]])
    assert name not in texts(rail)

    rail.canvas.event_generate("<Motion>", x=40, y=row_y(rail, "long"))
    assert rail.tip.current_text() == f"{name}\n2 values"

    rail.canvas.event_generate("<Motion>", x=40, y=row_y(rail, "text"))
    assert rail.tip.current_text() == ""


@pytest.mark.gui
def test_a_long_rail_scrolls_to_the_opened_item(root: tk.Tk, rail: Rail):
    assert not rail.scrollbar.winfo_manager()

    rail.set_items(MANY)
    root.update()
    assert rail.scrollbar.winfo_manager()

    rail.select("29")
    assert 0 < row_y(rail, "29") < rail.canvas.winfo_height()

    rail.canvas.event_generate("<MouseWheel>", delta=120)
    assert row_y(rail, "29") > rail.canvas.winfo_height() - 40


@pytest.mark.gui
def test_an_item_opened_before_the_window_shows_is_scrolled_to(root: tk.Tk):
    root.geometry(f"204x400{OFF_SCREEN}")
    rail = Rail(root, lambda _: None)
    rail.build()
    rail.set_items(MANY)
    rail.select("20")
    rail.pack(fill="both", expand=True)
    root.deiconify()
    root.update()

    assert 0 < row_y(rail, "20") < rail.canvas.winfo_height()


@pytest.mark.gui
def test_the_left_corners_stay_at_the_edges_when_scrolled_and_resized(root: tk.Tk, rail: Rail):
    rail.set_items(MANY)
    canvas = rail.canvas

    for height, scroll in ((400, "0"), (400, "0.4"), (250, "1"), (700, "1")):
        root.geometry(f"204x{height}{OFF_SCREEN}")
        root.update()
        rail.scrollbar.tk.call(rail.scrollbar.cget("command"), "moveto", scroll)
        root.update()
        top, bottom = (canvas.coords(corner) for corner in CORNERS)

        assert top == [0, canvas.canvasy(0)]
        assert bottom == [0, canvas.canvasy(canvas.winfo_height())]


@pytest.mark.gui
def test_the_left_corners_stay_above_a_repainted_row(rail: Rail):
    rail.select("text")
    focus(rail)

    assert [rail.canvas.gettags(i)[0] for i in rail.canvas.find_all()[-2:]] == list(CORNERS)


@pytest.mark.gui
def test_the_left_corners_cover_only_what_lies_outside_the_curve(root: tk.Tk, rail: Rail):
    last = CUT - 1

    for name in ("dark", "light", "dark"):
        theme.apply(root, name)
        root.update()
        background = root.winfo_rgb(theme.palette(name)["background"])
        expected = tuple(value >> 8 for value in background)

        for corner, outer in zip(CORNERS, (0, last), strict=True):
            image = rail.canvas.itemcget(corner, "image")

            assert root.tk.call(image, "get", 0, outer) == expected
            assert not root.tk.call(image, "transparency", "get", 0, outer)
            assert root.tk.call(image, "transparency", "get", last, last - outer)


def test_a_badge_turns_into_the_gear_when_its_page_opens(rail: Rail, clock: Clock):
    colours = theme.palette("dark")
    rail.select("app")
    rail.motion.finish()

    rail.select("time")
    frames(rail)
    assert rail.badges["app"].fill == colours["accent"]

    clock.now += 0.05
    frames(rail)
    closing, opening = rail.badges["app"], rail.badges["time"]
    assert 0 < closing.teeth < 1
    assert 0 < opening.teeth < 1
    assert opening.fill not in {colours["icon"], colours["accent"]}

    # The rows can change while it turns
    rail.set_items([replace(PAGES[0], summary="Other"), PAGES[2]])
    frames(rail)
    clock.now += 9
    frames(rail)
    assert (rail.badges["app"].teeth, rail.badges["time"].teeth) == (0, 1)
    assert rail.badges["time"].fill == colours["accent"]


def test_wheel_steps_add_up_while_the_rail_glides(rail: Rail, clock: Clock):
    rail.set_items(MANY)
    rail.update()
    step = rail.canvas.winfo_height() * STEP

    rail.canvas.event_generate("<MouseWheel>", delta=-120, x=40, y=40)
    frames(rail)
    clock.now = 0.05
    frames(rail)
    assert 0 < rail.canvas.canvasy(0) < step

    rail.canvas.event_generate("<MouseWheel>", delta=-120, x=40, y=40)
    frames(rail)
    clock.now = 9
    frames(rail)
    assert rail.canvas.canvasy(0) == pytest.approx(2 * step, abs=1)
    # The corners stay with the window
    assert rail.canvas.coords(CORNERS[False]) == [0, rail.canvas.canvasy(0)]
