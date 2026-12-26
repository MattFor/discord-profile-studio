import tkinter as tk
from collections.abc import Callable
from pathlib import Path

import pytest

from discord_profile_studio.core.config import Settings
from discord_profile_studio.gui import app as app_module, layout, motion
from discord_profile_studio.gui.app import TITLE, Application
from discord_profile_studio.gui.editor.sections.rpc import RpcSection
from discord_profile_studio.gui.favourites.strip import NAME
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models import Favourite
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.conftest import Clock, frames
from tests.integration.test_gui_smoke import (
    application,
    make,
    no_image_loads,
    notified,
    pump,
    repository,
    runner,
    saved_settings,
    shown,
)

__all__ = [
    "application",
    "make",
    "no_image_loads",
    "notified",
    "repository",
    "runner",
    "saved_settings",
]

pytestmark = pytest.mark.gui


def texts(canvas: tk.Canvas) -> list[str]:
    return [canvas.itemcget(item, "text") for item in canvas.find_all()]


def test_the_folded_strip_says_what_it_holds(
    application: Application, repository: FavouriteRepository
):
    shown(application)
    assert texts(application.strip.name) == [NAME, ""]

    repository.add(Favourite(name="One"))
    application.list_favourites()
    assert texts(application.strip.name) == [NAME, "1"]

    canvas = application.strip.name
    left, top, right, bottom = canvas.bbox("all")
    assert 0 <= left < right <= canvas.winfo_width()
    assert 0 <= top < bottom <= canvas.winfo_height()

    canvas.event_generate("<Button-1>", x=10, y=canvas.winfo_height() - 5)
    application.update()
    assert application.favourites.winfo_ismapped()


def test_the_favourites_slide_open_like_a_drawer(application: Application, clock: Clock):
    shown(application)

    application.fold(folded=False)
    frames(application)
    clock.now = 0.06
    frames(application)
    halfway, width = application.side.winfo_width(), application.favourites.winfo_width()
    assert layout.FOLDED_WIDTH < halfway < width
    # Its right side is at the edge
    assert application.favourites.winfo_x() == halfway - width

    clock.now = 9
    frames(application)
    assert application.side.winfo_width() == application.favourites.winfo_width() == width

    application.fold(folded=True)
    frames(application)
    clock.now = 20
    frames(application)
    assert application.side.winfo_width() == layout.FOLDED_WIDTH
    assert application.strip.winfo_ismapped()


def test_the_view_menu_switches_the_animations(
    application: Application, saved_settings: list[Settings]
):
    application.animated.set(True)
    application.set_animations(on=True)
    assert motion.enabled()
    assert saved_settings[-1].animations is True

    view = application.header.menus["View"]
    view.invoke("Animations")
    assert not motion.enabled()
    assert saved_settings[-1].animations is False
    assert application.status.message.get() == "Animations are off"


@pytest.fixture
def at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "GREET_MS", 1)


@pytest.mark.usefixtures("at_once")
def test_the_quick_guide_comes_once(make: Callable[..., Application], tmp_path: Path):
    first = make()
    first.greet()
    first.update()
    # Hidden in the tray, nobody would see it
    assert first.tour is None

    shown(first)
    pump(first, lambda: first.tour is not None)
    tour = first.tour
    assert tour is not None
    assert tour.title.get() == TITLE
    tour.skip.invoke()
    assert first.tour is None
    assert layout.load(tmp_path / "window.json").guided

    first.withdraw()
    first.deiconify()
    frames(first)
    assert first.tour is None
    first.destroy()

    second = make()
    second.greet()
    shown(second)
    frames(second)
    assert second.tour is None


def test_the_quick_guide_goes_through_the_window(application: Application):
    shown(application)
    application.editor.show(Section.ACCOUNT)
    application.header.menus["Help"].invoke("Quick guide")
    tour, presence = application.tour, application.editor.sections[Section.RPC]
    assert tour is not None
    assert isinstance(presence, RpcSection)
    window = (application.winfo_width(), application.winfo_height())
    seen: list[tuple[int, ...]] = []

    while application.tour is not None:
        application.update()
        left, top, right, bottom = tour.at[:4]
        assert 0 <= left < right <= window[0]
        assert 0 <= top < bottom <= window[1]
        card = tour.card
        assert card.winfo_x() + card.winfo_width() <= window[0]
        assert card.winfo_y() + card.winfo_height() <= window[1]
        seen.append(tour.at[:4])
        tour.next.invoke()

    # Only the first step is about the whole window, and no two about the same part
    assert seen[0] == (0, 0, *window)
    assert len(set(seen)) == len(seen) == len(tour.stops)
    assert presence.fields["client_id"].winfo_viewable()


def test_the_ring_follows_what_happens_in_the_window(application: Application):
    shown(application)
    application.show_tour()
    tour = application.tour
    assert tour is not None
    tour.forward()
    tour.forward()
    field = tour.at

    application.fold(folded=False)
    application.update()
    assert tour.at[0] > field[0]

    # The field is out of sight
    application.editor.show(Section.ACCOUNT)
    application.update()
    assert tour.at[:2] == (0, 0)


def test_the_window_opens_as_it_was_left(application: Application, clock: Clock):
    assert clock.now == 0
    shown(application)

    # What build() does, in a window that is on the screen like the launcher's
    application.restore_layout()

    assert not application.sliding.running
    assert application.strip.winfo_manager() == "pack"
    assert not application.favourites.winfo_manager()
