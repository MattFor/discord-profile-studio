import tkinter as tk
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.rail import RailItem
from discord_profile_studio.gui.components.rail_form import RADIUS, RailForm

pytestmark = pytest.mark.gui


def shown(root: tk.Tk) -> tuple[RailForm, list[str]]:
    chosen: list[str] = []
    body = RailForm(root, chosen.append)
    body.build()
    body.pack(fill="both", expand=True)
    return body, chosen


def labels(body: RailForm) -> list[tk.Label]:
    return [child for child in body.scroll.winfo_children() if type(child) is tk.Label]


def pixel(body: RailForm, index: int, x: int, y: int) -> str:
    red, green, blue = body.tk.call(str(body.corners[index]), "get", x, y)
    return f"#{red:02x}{green:02x}{blue:02x}"


def test_the_outer_corners_follow_the_theme(root: tk.Tk):
    theme.apply(root, "dark")
    body, _ = shown(root)
    root.deiconify()
    last = RADIUS - 1

    for name in ("dark", "light", "dark"):
        theme.apply(root, name)
        root.update()
        colours = theme.palette(name)

        assert pixel(body, 0, last, 0) == colours["background"]
        assert pixel(body, 0, 0, last) == colours["panel"]
        assert pixel(body, 1, last, last) == colours["background"]
        assert pixel(body, 1, 0, 0) == colours["panel"]


def test_the_corners_stay_at_the_outer_edge_when_resized(root: tk.Tk):
    body, _ = shown(root)
    root.deiconify()

    for width, height in ((700, 500), (420, 220), (900, 600)):
        root.geometry(f"{width}x{height}")
        root.update()
        form = body.scroll
        right = form.winfo_width() - RADIUS

        assert [(corner.winfo_x(), corner.winfo_y()) for corner in labels(body)] == [
            (right, 0),
            (right, form.winfo_height() - RADIUS),
        ]


def test_the_scrollbar_ends_before_the_corners(root: tk.Tk):
    body, _ = shown(root)
    ttk.Frame(body.scroll.inner, height=2000).pack()
    root.deiconify()
    root.geometry("600x300")
    root.update()
    bar = body.scroll.scrollbar

    assert bar.winfo_y() == RADIUS
    assert bar.winfo_y() + bar.winfo_height() == body.scroll.winfo_height() - RADIUS


def test_the_rail_reports_the_chosen_item(root: tk.Tk):
    body, chosen = shown(root)
    body.rail.set_items([RailItem("text", "Text")])

    body.rail.on_select("text")

    assert chosen == ["text"]
