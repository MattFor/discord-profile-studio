import tkinter as tk
from tkinter import ttk

import pytest

from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.components.tabs import INSET, Tabs
from tests.conftest import Clock, frames


@pytest.fixture
def tabs(root: tk.Tk) -> Tabs:
    theme.apply(root, "dark")
    root.geometry("400x200")
    root.deiconify()
    tabs = Tabs(root)
    tabs.pack(fill="both", expand=True)

    for name in ("Presence", "Widgets", "Account"):
        tabs.add(ttk.Frame(tabs), text=name)

    root.update()
    return tabs


def test_each_tab_has_its_place_in_the_row(tabs: Tabs):
    first, second, third = (tabs.span(tab) for tab in range(3))

    assert 0 <= first[0] < first[1] <= second[0] < second[1] <= third[0] < third[1]
    assert third[1] < tabs.winfo_width()
    assert shapes.STROKE < tabs.bottom() < tabs.winfo_height()


def test_the_stroke_is_pulled_to_the_tab_that_opens(tabs: Tabs, clock: Clock):
    start, end = tabs.span(0)[0] + INSET, tabs.span(2)[0] + INSET

    tabs.select(2)
    frames(tabs)
    assert tabs.brush.winfo_x() == start
    assert "alternate" in tabs.state()

    clock.now = 0.05
    frames(tabs)
    assert start < tabs.brush.winfo_x() < end
    width = tabs.span(2)[1] - tabs.span(2)[0]
    assert tabs.brush.winfo_width() > width

    clock.now = 9
    frames(tabs)
    assert not tabs.brush.winfo_ismapped()
    assert "alternate" not in tabs.state()


def test_a_second_tab_takes_the_stroke_from_where_it_is(tabs: Tabs, clock: Clock):
    tabs.select(2)
    frames(tabs)
    clock.now = 0.05
    frames(tabs)
    x = tabs.brush.winfo_x()

    tabs.select(1)
    frames(tabs)

    assert tabs.brush.winfo_x() == x


def test_without_motion_the_stroke_is_there_at_once(tabs: Tabs):
    tabs.select(1)
    tabs.update()

    assert not tabs.brush.winfo_ismapped()
    assert "alternate" not in tabs.state()
