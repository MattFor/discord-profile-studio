import tkinter as tk

import pytest

from discord_profile_studio.gui.components.color_picker import (
    FIELD_HEIGHT,
    HUE_HEIGHT,
    WIDTH,
    ColorPicker,
)

pytestmark = pytest.mark.gui


@pytest.fixture
def picker(root: tk.Tk) -> ColorPicker:
    widget = ColorPicker(root, "#5865f2")
    widget.build()
    widget.pack()
    # A hidden window takes no clicks
    root.deiconify()
    root.update()
    return widget


@pytest.fixture
def seen(picker: ColorPicker) -> list[str]:
    values: list[str] = []
    picker.value.trace_add("write", lambda *_: values.append(picker.value.get()))
    return values


# The ring for the focus is two pixels wide
def press(canvas: tk.Canvas, x: int, y: int, *more: tuple[int, int]) -> None:
    canvas.event_generate("<Button-1>", x=x + 2, y=y + 2)

    for at_x, at_y in more:
        canvas.event_generate("<B1-Motion>", x=at_x + 2, y=at_y + 2)

    canvas.event_generate("<ButtonRelease-1>", x=x + 2, y=y + 2)


def key(canvas: tk.Canvas, name: str) -> None:
    canvas.focus_force()
    canvas.update()
    canvas.event_generate(f"<KeyPress-{name}>")
    canvas.event_generate(f"<KeyRelease-{name}>")


def test_it_shows_the_first_colour_and_changes_nothing(picker: ColorPicker, seen: list[str]):
    assert picker.swatch.cget("bg") == picker.text.get() == "#5865F2"
    assert seen == []


@pytest.mark.parametrize(
    ("x", "y", "colour"),
    [
        (0, 0, "#FFFFFF"),
        (WIDTH - 1, FIELD_HEIGHT - 1, "#000000"),
        (WIDTH + 90, -40, "#0000FF"),
    ],
)
def test_the_field_sets_saturation_and_brightness(
    picker: ColorPicker, seen: list[str], x: int, y: int, colour: str
):
    picker.value.set("#000080")
    seen.clear()
    press(picker.field, WIDTH // 2, FIELD_HEIGHT // 2, (x, y))

    # Once, when the button goes up
    assert seen == [colour]
    assert picker.text.get() == picker.swatch.cget("bg") == colour


def test_the_image_has_the_colour_that_a_click_gives(picker: ColorPicker, seen: list[str]):
    for x, y in ((40, 20), (150, 75), (280, 130)):
        press(picker.field, x, y)
        drawn = picker.tk.call(str(picker.shades), "get", x, y)
        wanted = bytes.fromhex(seen[-1][1:])
        assert all(abs(a - b) <= 4 for a, b in zip(drawn, wanted, strict=True))


def test_the_strip_sets_the_hue_only(picker: ColorPicker, seen: list[str]):
    picker.value.set("#FF0000")
    press(picker.strip, round((WIDTH - 1) / 3), HUE_HEIGHT // 2)

    red, green, blue = bytes.fromhex(seen[-1][1:])
    assert green == 255
    assert red < 8
    assert blue < 8


def test_white_keeps_the_hue(picker: ColorPicker):
    picker.value.set("#0000FF")
    hue = picker.parts[0]

    picker.value.set("#FFFFFF")

    assert picker.parts == (hue, 0, 1)


def test_the_arrow_keys_move_the_colour(picker: ColorPicker, seen: list[str]):
    picker.value.set("#FF0000")
    seen.clear()

    key(picker.field, "Left")
    key(picker.field, "Right")
    key(picker.field, "Right")
    key(picker.strip, "Right")

    # The third one is at the edge already
    assert seen == ["#FF0505", "#FF0000", "#FF1F00"]


def test_a_typed_colour_is_used_as_soon_as_it_is_whole(picker: ColorPicker, seen: list[str]):
    picker.text.set("#ea58")
    assert picker.entry.instate(["invalid"])
    assert seen == []

    picker.text.set("ea580c")

    assert picker.entry.instate(["!invalid"])
    assert seen == ["#EA580C"]
    assert picker.swatch.cget("bg") == "#EA580C"
    # Not rewritten under the cursor
    assert picker.text.get() == "ea580c"


def test_a_colour_from_outside_shows_everywhere(picker: ColorPicker):
    picker.text.set("nothing")

    picker.value.set("#123456")

    assert picker.text.get() == picker.swatch.cget("bg") == "#123456"
    assert picker.entry.instate(["!invalid"])


def test_an_unusable_colour_from_outside_leaves_the_picker(picker: ColorPicker):
    picker.value.set("nothing")

    assert picker.swatch.cget("bg") == "#5865F2"
