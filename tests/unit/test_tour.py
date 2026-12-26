import tkinter as tk
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.tour import GAP, MARGIN, ROOM, Box, Stop, Tour, beside
from tests.conftest import Clock, frames

WINDOW = (1000, 600)
CARD = (300, 150)


@pytest.mark.parametrize(
    ("part", "place"),
    [
        ((0, 0, *WINDOW), (350, 225)),
        # On the right, under it, on the left, over it
        ((0, 40, 60, 560), (60 + GAP, 40)),
        ((300, 40, 900, 90), (300, 90 + GAP)),
        ((600, 40, 990, 560), (600 - GAP - 300, 40)),
        ((200, 500, 900, 590), (200, 500 - GAP - 150)),
        # Never out of the window
        ((0, 590, 60, 600), (60 + GAP, 600 - 150 - MARGIN)),
        ((100, 100, 900, 500), (100, 600 - 150 - MARGIN)),
    ],
)
def test_the_card_finds_room_beside_the_part(part: Box, place: tuple[int, int]):
    assert beside(part, CARD, WINDOW) == place


@pytest.fixture
def ended() -> list[bool]:
    return []


@pytest.fixture
def label(root: tk.Tk) -> ttk.Label:
    theme.apply(root, "dark")
    root.geometry("800x500")
    root.deiconify()
    label = ttk.Label(root, text="A part")
    label.place(x=100, y=80, width=120, height=30)
    root.update()
    return label


@pytest.fixture
def tour(root: tk.Tk, label: ttk.Label, ended: list[bool]) -> Tour:
    stops = [
        Stop("Hello", "The whole window"),
        Stop("Part", "One part", lambda: label),
        Stop("Box", "Some place", lambda: (300, 200, 400, 260)),
    ]
    tour = Tour(root, stops, lambda: ended.append(True))
    tour.start()
    root.update()
    return tour


def ring(tour: Tour) -> tuple[int, ...]:
    tour.window.update()
    left, top = tour.ring[0].winfo_x(), tour.ring[0].winfo_y()
    right = tour.ring[3].winfo_x() + tour.ring[3].winfo_width()
    return left, top, right, tour.ring[1].winfo_y() + tour.ring[1].winfo_height()


def test_the_steps_go_from_part_to_part_and_back(tour: Tour):
    assert ring(tour) == (0, 0, 800, 500)
    assert not tour.back.winfo_ismapped()

    tour.next.invoke()
    assert ring(tour) == (100 - ROOM, 80 - ROOM, 220 + ROOM, 110 + ROOM)
    assert (tour.title.get(), tour.place.get()) == ("Part", "2 of 3")

    tour.next.invoke()
    assert ring(tour) == (300, 200, 400, 260)
    assert not tour.skip.winfo_ismapped()

    tour.back.invoke()
    assert tour.title.get() == "Part"


def test_done_takes_everything_away(tour: Tour, ended: list[bool]):
    for _ in range(3):
        assert ended == []
        tour.next.invoke()

    assert ended == [True]
    assert not any(part.winfo_exists() for part in (*tour.ring, tour.card))


def test_escape_ends_it(tour: Tour, ended: list[bool]):
    tour.next.focus_force()
    tour.window.update()

    tour.next.event_generate("<Escape>")

    assert ended == [True]


def test_the_ring_follows_its_part(tour: Tour, label: ttk.Label):
    tour.forward()
    label.place(x=300)
    tour.window.update()

    tour.follow()
    assert ring(tour)[0] == 300 - ROOM

    label.place_forget()
    tour.window.update()
    tour.follow()
    assert ring(tour) == (0, 0, 800, 500)


def test_the_ring_glides(tour: Tour, clock: Clock):
    tour.forward()
    frames(tour.window)
    clock.now = 0.1
    frames(tour.window)
    left, _, right, _ = ring(tour)
    assert 0 < left < 100 - ROOM
    assert 220 + ROOM < right < 800

    clock.now = 9
    frames(tour.window)
    assert ring(tour)[0] == 100 - ROOM


def test_it_takes_the_colours_of_a_new_theme(tour: Tour):
    theme.apply(tour.window, "light", "#ea580c")
    tour.window.update()

    accent = theme.colours(tour.window)["accent"]
    assert accent != theme.palette("dark")["accent"]
    assert {str(part.cget("background")) for part in (*tour.ring, tour.card)} == {accent}
