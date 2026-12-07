from pathlib import Path

import pytest

from discord_profile_studio.gui import layout
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import Favourite


def test_previewed_is_the_hovered_favourite_while_one_is_hovered():
    state = AppState()
    hovered = Favourite(name="Gaming")

    state.set_hovered(hovered)
    assert state.previewed is hovered

    state.set_hovered(None)
    assert state.previewed is state.current


def test_listeners_get_the_previewed_favourite_until_they_unsubscribe():
    state = AppState()
    seen: list[str] = []
    unsubscribe = state.subscribe(lambda favourite: seen.append(favourite.name))

    state.set_current(Favourite(name="Coding"))
    unsubscribe()
    state.set_current(Favourite(name="Gaming"))

    assert seen == ["Coding"]


def test_a_listener_may_unsubscribe_while_being_notified():
    state = AppState()
    seen: list[str] = []
    unsubscribe = state.subscribe(lambda _: unsubscribe())
    state.subscribe(lambda favourite: seen.append(favourite.name))

    state.set_current(Favourite(name="Coding"))
    state.notify()

    assert seen == ["Coding", "Coding"]


def test_set_current_clears_dirty():
    state = AppState()
    state.dirty = True

    state.set_current(Favourite(name="Coding"))

    assert state.dirty is False


def test_watchers_hear_when_dirty_flips_but_not_when_it_stays():
    state = AppState()
    calls: list[bool] = []
    state.watch(lambda: calls.append(state.dirty))

    state.dirty = True
    state.dirty = True
    state.dirty = False

    assert calls == [True, False]


def test_watchers_hear_a_new_current_favourite_and_a_save():
    state = AppState()
    calls: list[str] = []
    unwatch = state.watch(lambda: calls.append(state.current.name))

    state.set_current(Favourite(name="Coding"))
    state.dirty = True
    state.saved()

    assert calls == ["Coding", "Coding", "Coding"]
    assert state.dirty is False

    unwatch()
    state.set_current(Favourite(name="Gaming"))

    assert calls == ["Coding", "Coding", "Coding"]


def test_a_hover_reaches_listeners_but_not_watchers():
    state = AppState()
    watched: list[str] = []
    listened: list[str] = []
    state.watch(lambda: watched.append("changed"))
    state.subscribe(lambda favourite: listened.append(favourite.name))

    state.set_hovered(Favourite(name="Gaming"))

    assert watched == []
    assert listened == ["Gaming"]


MINIMUMS = (190, 440, 340)


def test_fit_keeps_wanted_widths_while_there_is_room():
    assert layout.fit(1400, 240, 360, MINIMUMS, 6) == (240, 360)


def test_fit_shrinks_the_sides_in_proportion_down_to_their_minimums():
    favourites, preview = layout.fit(1000, 290, 440, MINIMUMS, 6)

    assert favourites + preview == 1000 - 2 * 6 - 440
    assert favourites - 190 == preview - 340

    assert layout.fit(500, 290, 440, MINIMUMS, 6) == (190, 340)


def test_clamp_stops_each_sash_at_the_pane_minimums():
    assert layout.clamp(1300, (20, 900), MINIMUMS, 6) == (190, 900)
    assert layout.clamp(1300, (250, 1250), MINIMUMS, 6) == (250, 1300 - 6 - 340)
    assert layout.clamp(1300, (250, 300), MINIMUMS, 6) == (250, 250 + 6 + 440)


def test_min_width_fits_every_pane_and_sash():
    assert layout.min_width(MINIMUMS, 6) == sum(MINIMUMS) + 12 + 2 * layout.PADDING


def test_geometry_fits_the_screen_and_drops_an_off_screen_position():
    screen, minimum = (1920, 1080), (1000, 440)

    assert layout.WindowLayout(1200, 700, 50, 60).geometry(screen, minimum) == "1200x700+50+60"
    assert layout.WindowLayout(4000, 300).geometry(screen, minimum) == "1920x440"
    assert layout.WindowLayout(1200, 700, 2500, 60).geometry(screen, minimum) == "1200x700"
    assert layout.WindowLayout(1200, 700, -1150, 60).geometry(screen, minimum) == "1200x700"


def test_geometry_keeps_a_position_on_any_connected_monitor():
    screen, minimum = (1920, 1080), (1000, 440)
    monitors = [(-1920, 0, 0, 1080), (0, 0, 1920, 1080), (1920, -1080, 3840, 0)]

    assert (
        layout.WindowLayout(1200, 700, -1500, 60).geometry(screen, minimum, monitors)
        == "1200x700+-1500+60"
    )
    assert (
        layout.WindowLayout(1200, 700, 2000, -900).geometry(screen, minimum, monitors)
        == "1200x700+2000+-900"
    )
    assert (
        layout.WindowLayout(1200, 700, 5000, 60).geometry(screen, minimum, monitors) == "1200x700"
    )


def test_parse_xrandr_monitors_reads_positive_and_negative_offsets():
    from discord_profile_studio.gui.app import parse_xrandr_monitors  # noqa: PLC0415

    output = (
        "Monitors: 2\n"
        " 0: +*DP-1 1920/527x1080/296+0+0  DP-1\n"
        " 1: +HDMI-1 2560/597x1440/336-2560-360  HDMI-1\n"
    )

    assert parse_xrandr_monitors(output) == [(0, 0, 1920, 1080), (-2560, -360, 0, 1080)]


def test_the_layout_round_trips(tmp_path: Path):
    path = tmp_path / "window.json"
    saved = layout.WindowLayout(1500, 900, -20, 30, maximised=True, favourites=250, preview=400)

    layout.save(path, saved)

    assert layout.load(path) == saved


@pytest.mark.parametrize(
    "text",
    ["not json", "[1, 2]", '{"width": "wide", "height": -5, "maximised": 1, "x": 1.5}'],
)
def test_a_broken_layout_file_falls_back_to_the_defaults(tmp_path: Path, text: str):
    path = tmp_path / "window.json"
    path.write_text(text, encoding="utf-8")

    assert layout.load(path) == layout.WindowLayout()


def test_a_missing_layout_file_gives_the_defaults(tmp_path: Path):
    assert layout.load(tmp_path / "missing.json") == layout.WindowLayout()


def test_good_fields_survive_beside_bad_ones(tmp_path: Path):
    path = tmp_path / "window.json"
    path.write_text('{"width": 1400, "height": "tall", "favourites": 260}', encoding="utf-8")

    loaded = layout.load(path)

    assert (loaded.width, loaded.height, loaded.favourites) == (
        1400,
        layout.WINDOW_HEIGHT,
        260,
    )
