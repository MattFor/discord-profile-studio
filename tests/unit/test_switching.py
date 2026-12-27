import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

from discord_profile_studio.core.exceptions import RpcError
from discord_profile_studio.models import Favourite, Presence
from discord_profile_studio.models.presence import ActivityType, When
from discord_profile_studio.rpc.background import BackgroundPresence, Status
from discord_profile_studio.rpc.switching import Switcher, choose, within
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import programs


def favourite(name: str, **when: Any) -> Favourite:
    return Favourite(name, Presence(when=When(**when)))


@pytest.mark.parametrize(
    ("start", "end", "now", "inside"),
    [
        ("09:00", "17:00", "09:00", True),
        ("09:00", "17:00", "17:00", False),
        ("09:00", "17:00", "08:59", False),
        ("22:00", "02:00", "23:30", True),
        ("22:00", "02:00", "01:59", True),
        ("22:00", "02:00", "12:00", False),
        ("", "08:00", "00:00", True),
        ("18:00", "", "23:59", True),
        ("", "", "12:00", True),
    ],
)
def test_a_time_of_day_can_go_past_midnight(start: str, end: str, now: str, *, inside: bool):
    assert within(start, end, now) is inside


def test_a_program_counts_more_than_a_time_and_a_time_more_than_a_turn():
    found = [
        favourite("Plain"),
        favourite("Turns", rotate=True),
        favourite("Evening", start="18:00", end="23:00"),
        favourite("Blender", program="Blender.exe"),
        favourite("Late Blender", program="blender", start="22:00"),
    ]

    assert choose(found, {"blender"}, "19:00", 0) == ["Blender"]
    assert choose(found, set(), "19:00", 0) == ["Evening"]
    assert choose(found, set(), "10:00", 0) == ["Turns"]
    assert choose(found[:1], {"blender"}, "10:00", 0) == []
    assert choose(found[4:], {"blender"}, "10:00", 0) == []


def test_favourites_that_discord_shows_together_are_all_chosen():
    song, film = favourite("Song", start="18:00"), favourite("Film", rotate=True)
    second = favourite("Second film", rotate=True)
    song.presence.activity_type = ActivityType.LISTENING
    film.presence.activity_type = second.presence.activity_type = ActivityType.WATCHING
    game, other = favourite("Game", program="game"), favourite("Other", start="18:00")
    found = [other, song, film, second, game]

    assert choose(found, {"game"}, "19:00", 0) == ["Game", "Song", "Film"]
    assert choose(found, {"game"}, "19:00", 1) == ["Game", "Song", "Second film"]
    assert choose(found, set(), "19:00", 0) == ["Other", "Song", "Film"]


def test_favourites_take_turns_only_with_others_that_fit():
    found = [
        favourite("One", rotate=True),
        favourite("Two", rotate=True),
        favourite("Night", rotate=True, start="22:00", end="06:00"),
        favourite("Later night", rotate=True, start="23:00", end="06:00"),
    ]

    assert [choose(found, set(), "12:00", turn) for turn in range(3)] == [["One"], ["Two"], ["One"]]
    assert [choose(found, set(), "22:30", turn) for turn in range(2)] == [["Night"], ["Night"]]
    assert [choose(found, set(), "23:30", turn) for turn in range(2)] == [
        ["Night"],
        ["Later night"],
    ]


class FakePresence:
    def __init__(self) -> None:
        self.shown: list[str] = []
        self.calls: list[str] = []

    def show(self, name: str) -> None:
        self.calls.append(name)

        if name == "Refused":
            msg = "Discord says no"
            raise RpcError(msg)

        self.shown.append(name)

    def status(self) -> Status | None:
        return Status(tuple(self.shown), connected=True) if self.shown else None

    def stop(self, name: str) -> None:
        self.calls.append(f"stop {name}")
        self.shown.remove(name)


def switcher(tmp_path: Path, presence: FakePresence, *found: Favourite) -> Switcher:
    repository = FavouriteRepository(tmp_path / "favourites.json")

    for one in found:
        repository.add(one)

    made = Switcher(repository, cast("BackgroundPresence", cast("object", presence)))
    made.running = set
    made.now = lambda: "12:00"
    return made


def test_it_acts_only_when_the_choice_changes(tmp_path: Path):
    presence = FakePresence()
    made = switcher(tmp_path, presence, favourite("Blender", program="blender"))
    assert made.usable()
    assert made.step() == []

    made.running = lambda: {"blender"}
    assert made.step() == ["Blender"]
    assert made.step() == []

    # Stopped by hand while the program still runs
    presence.stop("Blender")
    assert made.step() == []

    made.running = set
    presence.shown = ["Mine", "Blender"]
    assert made.step() == []
    assert presence.calls == ["Blender", "stop Blender", "stop Blender"]
    assert presence.shown == ["Mine"]


def test_it_leaves_a_presence_that_was_started_by_hand(tmp_path: Path):
    presence = FakePresence()
    made = switcher(tmp_path, presence, favourite("Noon", start="12:00", end="13:00"))
    made.step()
    presence.shown = ["Mine"]

    made.now = lambda: "13:00"
    made.step()

    assert presence.calls == ["Noon"]


def test_a_refused_favourite_is_tried_once(tmp_path: Path):
    presence = FakePresence()
    made = switcher(tmp_path, presence, favourite("Refused", rotate=True))

    with pytest.raises(RpcError):
        made.step()

    assert made.step() == []
    assert presence.calls == ["Refused"]


def test_the_programs_are_only_listed_for_a_condition(tmp_path: Path):
    def forbidden() -> set[str]:
        pytest.fail("listed the programs")

    made = switcher(tmp_path, FakePresence(), favourite("Turns", rotate=True))
    made.running = forbidden
    made.clock = lambda: 0.0

    assert made.step() == ["Turns"]


@pytest.mark.parametrize(
    "name", ["Blender.exe", "/usr/bin/blender", r"C:\Apps\Blender.EXE", "blender\n", " blender "]
)
def test_a_program_has_one_name(name: str):
    assert programs.plain(name) == "blender"


# On each system of the CI
def test_this_program_is_among_the_ones_that_run():
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as child:
        try:
            found = programs.running()
        finally:
            child.kill()

    assert "" not in found
    assert any(name.startswith("python") for name in found), found
