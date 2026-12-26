import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from copy import deepcopy
from datetime import UTC, datetime

import pytest

from discord_profile_studio.core.entry import BAD_NUMBER, BAD_TIME
from discord_profile_studio.gui.editor import asset_picker
from discord_profile_studio.gui.editor.asset_picker import LOADING
from discord_profile_studio.gui.editor.sections.rpc import (
    DISPLAYS,
    MODES,
    PAGES,
    TYPES,
    RpcSection,
)
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import (
    ActivityType,
    Asset,
    Button,
    Favourite,
    Party,
    Presence,
    StatusDisplay,
    TimestampMode,
    Timestamps,
)
from discord_profile_studio.models.presence import When

pytestmark = pytest.mark.gui

CLIENT = "123456789012345678"
OTHER = "876543210987654321"
START = 1_790_000_001
END = 1_790_003_662
MILLISECONDS = 1_790_000_000_000_000
REPEATED_HOUR = [1_792_888_200, 1_792_891_800, 1_793_511_000, 1_793_514_600]


def full() -> Presence:
    return Presence(
        client_id=CLIENT,
        name="Studio",
        activity_type=ActivityType.LISTENING,
        status_display=StatusDisplay.STATE,
        details="Writing tests",
        details_url="https://example.com/details",
        state="In a party",
        state_url="https://example.com/state",
        large_image=Asset("logo", "Logo", "https://example.com/logo"),
        small_image=Asset("badge", "Badge", "https://example.com/badge"),
        party=Party(2, 5),
        timestamps=Timestamps(TimestampMode.CUSTOM, START, END),
        buttons=[Button("Repo", "https://example.com"), Button("Docs", "https://example.org")],
    )


def local(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def local_text(moment: int) -> str:
    return datetime.fromtimestamp(moment, UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def put(section: RpcSection, path: str, text: str) -> None:
    section.fields[path].variable.set(text)


def text(section: RpcSection, path: str) -> str:
    return section.fields[path].variable.get()


def problem(section: RpcSection, path: str) -> str:
    return section.fields[path].problem.get()


def marks(section: RpcSection) -> dict[str, str]:
    return {path: problem(section, path) for path in section.fields if problem(section, path)}


def enabled(section: RpcSection, path: str) -> bool:
    return section.fields[path].entry.instate(["!disabled"])


def inside(widget: tk.Misc, frame: tk.Misc) -> bool:
    return str(widget).startswith(f"{frame}.")


def open_pages(section: RpcSection) -> list[str]:
    return [key for key, page in section.pages.items() if page.winfo_manager()]


def summaries(section: RpcSection) -> dict[str, str]:
    return {item.key: item.summary for item in section.rail.items}


def to_fix(section: RpcSection) -> dict[str, str]:
    return {item.key: item.summary for item in section.rail.items if item.problem}


class Listing:
    def __init__(self) -> None:
        self.gate: threading.Event = threading.Event()
        self.gate.set()
        self.threads: list[threading.Thread] = []

    def list(self, client_id: str) -> dict[str, str]:
        self.threads.append(threading.current_thread())
        self.gate.wait(5)
        return {f"art of {client_id}": "1"}


@pytest.fixture(autouse=True)
def listing(monkeypatch: pytest.MonkeyPatch) -> Iterator[Listing]:
    fake = Listing()
    monkeypatch.setattr(asset_picker, "application_assets", fake.list)
    monkeypatch.setattr(asset_picker, "forget_assets", lambda: None)
    yield fake
    fake.gate.set()


@pytest.fixture
def section(root: tk.Tk, state: AppState) -> RpcSection:
    section = RpcSection(root, state)
    section.build()
    section.pack(fill="both", expand=True)
    return section


def wait(root: tk.Tk, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5

    while not condition():
        assert time.monotonic() < deadline, "the condition never became true"
        root.update()
        time.sleep(0.01)


def load_names(root: tk.Tk, section: RpcSection) -> None:
    for picker in section.pickers:
        picker.load_button.invoke()

    wait(root, lambda: all(picker.notice.get() != LOADING for picker in section.pickers))


ROUND_TRIPS = [
    pytest.param(Presence(), id="empty"),
    pytest.param(full(), id="every field"),
    *[pytest.param(Presence(activity_type=kind), id=f"type {kind.name}") for kind in ActivityType],
    *[
        pytest.param(Presence(status_display=shown), id=f"display {shown.name}")
        for shown in StatusDisplay
    ],
    *[
        pytest.param(Presence(timestamps=Timestamps(mode, START, END)), id=f"time {mode.name}")
        for mode in TimestampMode
    ],
    *[
        pytest.param(Presence(timestamps=Timestamps(TimestampMode.CUSTOM, moment)), id=f"{moment}")
        for moment in (0, -1, MILLISECONDS, -MILLISECONDS, 10**30, *REPEATED_HOUR)
    ],
    pytest.param(Presence(client_id=f" {CLIENT}\n"), id="client ID with spaces around"),
    pytest.param(Presence(details="  a\tb\nc \U0001f600 "), id="unusual characters"),
    pytest.param(Presence(details="x" * 500, details_url="y" * 900), id="long text"),
    pytest.param(Presence(party=Party(-1, -20)), id="negative party"),
    pytest.param(Presence(buttons=[Button()]), id="one empty button"),
    pytest.param(Presence(buttons=[Button(), Button("a", "b"), Button()]), id="gaps in buttons"),
    pytest.param(Presence(buttons=[Button(f"{i}", "u") for i in range(4)]), id="four buttons"),
]


@pytest.mark.parametrize("presence", ROUND_TRIPS)
def test_reading_and_writing_changes_nothing(
    section: RpcSection, state: AppState, presence: Presence
):
    original = deepcopy(presence)
    state.set_current(Favourite(name="Other", presence=presence))

    section.read()
    section.write()

    assert section.to_model() == original
    assert state.current.presence == original


def test_reading_and_writing_the_favourite_changes_nothing(section: RpcSection, state: AppState):
    section.write()

    assert state.current.presence == state.loaded.presence


def test_the_form_shows_every_value(section: RpcSection):
    section.from_model(full())

    assert {path: text(section, path) for path in section.fields} == {
        "client_id": CLIENT,
        "name": "Studio",
        "activity_type": "Listening to",
        "status_display": "State",
        "details": "Writing tests",
        "details_url": "https://example.com/details",
        "state": "In a party",
        "state_url": "https://example.com/state",
        "large_image.key": "logo",
        "large_image.text": "Logo",
        "large_image.url": "https://example.com/logo",
        "small_image.key": "badge",
        "small_image.text": "Badge",
        "small_image.url": "https://example.com/badge",
        "party.size": "2",
        "party.maximum": "5",
        "timestamps.mode": "Custom",
        "timestamps.start": local_text(START),
        "timestamps.end": local_text(END),
        "buttons.0.label": "Repo",
        "buttons.0.url": "https://example.com",
        "buttons.1.label": "Docs",
        "buttons.1.url": "https://example.org",
        "when.program": "",
        "when.start": "",
        "when.end": "",
        "when.rotate": "Takes no turns",
    }


def test_a_form_filled_in_by_hand_gives_the_same_presence(section: RpcSection):
    section.from_model(full())
    typed = {path: text(section, path) for path in section.fields}
    section.from_model(Presence())

    for path, value in typed.items():
        put(section, path, value)

    assert section.to_model() == full()
    assert not marks(section)


def test_every_choice_has_its_own_caption():
    for captions, kind in (
        (TYPES, ActivityType),
        (DISPLAYS, StatusDisplay),
        (MODES, TimestampMode),
    ):
        assert set(captions) == set(kind)
        assert len(set(captions.values())) == len(kind)


def test_text_longer_than_discord_takes_is_kept_and_marked(section: RpcSection):
    section.from_model(Presence(client_id=CLIENT, details="x" * 300))

    assert text(section, "details") == "x" * 300
    assert marks(section) == {"details": "Use at most 128 characters, now 300"}


def test_filling_the_form_leaves_the_favourite_saved_and_tells_nobody(
    section: RpcSection, state: AppState
):
    state.set_current(Favourite(name="Other", presence=full()))
    heard: list[Favourite] = []
    state.subscribe(heard.append)

    section.read()

    assert not state.dirty
    assert not heard


def test_an_edit_updates_the_favourite_marks_it_unsaved_and_tells_the_preview_once(
    section: RpcSection, state: AppState
):
    heard: list[str] = []
    state.subscribe(lambda favourite: heard.append(favourite.presence.details))

    put(section, "details", "Edited")

    assert state.current.presence.details == "Edited"
    assert state.dirty
    assert heard == ["Edited"]


def test_an_edit_leaves_the_given_presence_alone(section: RpcSection):
    given = full()
    section.from_model(given)

    put(section, "large_image.key", "other")
    put(section, "buttons.0.label", "Other")

    assert given == full()
    assert section.to_model() != given


def test_choosing_the_selected_entry_again_is_no_edit(section: RpcSection, state: AppState):
    section.from_model(full())
    put(section, "activity_type", TYPES[ActivityType.LISTENING])
    assert not state.dirty

    put(section, "activity_type", TYPES[ActivityType.WATCHING])
    assert state.dirty

    state.dirty = False
    put(section, "activity_type", TYPES[ActivityType.WATCHING])
    assert not state.dirty

    put(section, "activity_type", TYPES[ActivityType.LISTENING])
    assert state.dirty


def test_an_edit_refreshes_the_marks(section: RpcSection):
    section.from_model(full())

    put(section, "state", "x")
    assert marks(section) == {"state": "Use at least 2 characters"}

    put(section, "state", "xy")
    assert not marks(section)


def test_spaces_around_a_typed_client_id_are_dropped(section: RpcSection):
    put(section, "client_id", f" {CLIENT} ")

    assert section.to_model().client_id == CLIENT
    assert problem(section, "client_id") == ""


def test_custom_times_are_enabled_only_in_custom_mode(section: RpcSection):
    for mode, caption in MODES.items():
        put(section, "timestamps.mode", caption)
        expected = mode is TimestampMode.CUSTOM

        assert enabled(section, "timestamps.start") is expected
        assert enabled(section, "timestamps.end") is expected


def test_custom_times_survive_another_mode_with_their_seconds(section: RpcSection):
    section.from_model(full())
    shown = text(section, "timestamps.start"), text(section, "timestamps.end")

    put(section, "timestamps.mode", MODES[TimestampMode.NONE])
    assert section.to_model().timestamps == Timestamps(TimestampMode.NONE, START, END)

    put(section, "timestamps.mode", MODES[TimestampMode.CUSTOM])
    assert section.to_model() == full()
    assert (text(section, "timestamps.start"), text(section, "timestamps.end")) == shown


def test_typed_times_are_local(section: RpcSection):
    put(section, "timestamps.mode", MODES[TimestampMode.CUSTOM])
    put(section, "timestamps.start", "2027-01-31 18:30:07")

    assert section.to_model().timestamps.start == local("2027-01-31 18:30:07")


@pytest.mark.parametrize("moment", REPEATED_HOUR)
def test_typing_a_loaded_time_back_gives_the_same_moment(section: RpcSection, moment: int):
    section.from_model(Presence(timestamps=Timestamps(TimestampMode.CUSTOM, moment)))
    shown = text(section, "timestamps.start")

    put(section, "timestamps.start", "2027-01-31 18:30:07")
    put(section, "timestamps.start", shown)

    assert section.to_model().timestamps.start == moment


@pytest.mark.parametrize("typed", ["12a", "1_000", "1.5", "-", "1 2", "\u0663", "9" * 5000])
def test_an_invalid_number_is_marked_and_the_last_valid_one_stays(section: RpcSection, typed: str):
    section.from_model(full())
    put(section, "party.maximum", "12")
    put(section, "party.maximum", typed)

    assert section.to_model().party == Party(2, 12)
    assert marks(section) == {"party.maximum": BAD_NUMBER.capitalize()}

    put(section, "party.maximum", "7")
    assert section.to_model().party == Party(2, 7)
    assert not marks(section)


@pytest.mark.parametrize(
    "typed",
    [
        "2027-01",
        "2027-01-31",
        "2027-01-31 18:30",
        "2027-01-31 18:30:4",
        "2027-1-31 18:30:45",
        "2027-02-30 10:00:00",
        "0001-01-01 00:00:00",
        "x",
    ],
)
def test_an_invalid_time_is_marked_and_the_last_valid_one_stays(section: RpcSection, typed: str):
    section.from_model(full())
    put(section, "timestamps.end", typed)

    assert section.to_model() == full()
    assert marks(section) == {"timestamps.end": BAD_TIME[:1].upper() + BAD_TIME[1:]}


def test_only_edited_texts_that_are_no_values_are_left_out(section: RpcSection):
    party = Party(10**20, 10**20)
    stored = Presence(party=party, timestamps=Timestamps(TimestampMode.CUSTOM, MILLISECONDS))
    section.from_model(stored)
    assert section.to_save(stored) == (stored, {})

    put(section, "party.size", "12a")
    put(section, "timestamps.end", "2027-")
    assert section.to_save(stored)[1] == {
        section.fields["party.size"]: "12a",
        section.fields["timestamps.end"]: "2027-",
    }

    put(section, "timestamps.mode", MODES[TimestampMode.NONE])
    assert section.to_save(stored)[1] == {section.fields["party.size"]: "12a"}


def test_a_value_that_does_not_fit_a_stored_one_beside_it_is_left_out_too(section: RpcSection):
    stored = Presence(party=Party(4, 8))
    section.from_model(stored)
    put(section, "party.size", "1")
    put(section, "party.size", "1x")
    put(section, "party.maximum", "2")

    assert section.to_save(stored) == (
        stored,
        {section.fields["party.size"]: "1x", section.fields["party.maximum"]: "2"},
    )

    put(section, "party.maximum", "6")
    saved, left_out = section.to_save(stored)
    assert saved.party == Party(4, 6)
    assert left_out == {section.fields["party.size"]: "1x"}


def test_a_half_typed_time_is_not_saved_when_the_mode_does_not_use_it(section: RpcSection):
    stored = Presence()
    section.from_model(stored)
    put(section, "timestamps.mode", MODES[TimestampMode.CUSTOM])
    put(section, "timestamps.start", "2027-01-31 18:30:45")
    put(section, "timestamps.start", "2027-01-31 18:30:4")
    put(section, "timestamps.mode", MODES[TimestampMode.NONE])

    assert section.to_save(stored) == (stored, {})


def test_typing_back_a_loaded_number_too_long_to_edit_restores_it(section: RpcSection):
    section.from_model(Presence(party=Party(1, 10**18)))
    put(section, "party.maximum", "1" + "0" * 17)
    put(section, "party.maximum", "1" + "0" * 18)

    assert section.to_model().party == Party(1, 10**18)


def test_emptied_numbers_and_times_give_zero_and_none(section: RpcSection):
    section.from_model(full())

    for path in ("party.size", "party.maximum", "timestamps.start", "timestamps.end"):
        put(section, path, "")

    presence = section.to_model()
    assert presence.party == Party(0, 0)
    assert presence.timestamps == Timestamps(TimestampMode.CUSTOM, None, None)
    assert marks(section) == {"timestamps.end": "Set a start or an end"}


def test_a_half_typed_time_is_not_marked_while_it_is_disabled(section: RpcSection):
    section.from_model(full())
    put(section, "timestamps.start", "2027-")
    put(section, "timestamps.mode", MODES[TimestampMode.NONE])
    assert not marks(section)

    put(section, "timestamps.mode", MODES[TimestampMode.CUSTOM])
    assert set(marks(section)) == {"timestamps.start"}


def test_a_moment_without_a_date_is_shown_as_stored_and_marked(section: RpcSection):
    timestamps = Timestamps(TimestampMode.CUSTOM, MILLISECONDS)
    section.from_model(Presence(client_id=CLIENT, timestamps=timestamps))

    assert text(section, "timestamps.start") == str(MILLISECONDS)
    assert set(marks(section)) == {"timestamps.start"}


def test_a_problem_of_the_party_is_shown_under_its_maximum(section: RpcSection):
    section.from_model(full())
    put(section, "party.size", "6")

    assert marks(section) == {"party.maximum": "Set a size that is not above the maximum"}


def test_buttons_without_a_row_are_kept_when_the_others_are_edited(section: RpcSection):
    buttons = [Button(f"B{i}", "https://example.com") for i in range(4)]
    section.from_model(Presence(client_id=CLIENT, buttons=buttons))

    put(section, "buttons.1.label", "Edited")
    put(section, "buttons.0.label", "")
    put(section, "buttons.0.url", "")

    assert section.to_model().buttons == [
        Button(),
        Button("Edited", "https://example.com"),
        *buttons[2:],
    ]


def test_problems_of_buttons_without_a_row_are_shown_below_the_rows(section: RpcSection):
    buttons = [Button("A", "https://example.com") for _ in range(2)]
    section.from_model(Presence(client_id=CLIENT, buttons=[*buttons, Button("C")]))

    lines = section.buttons_problem.get().splitlines()
    assert lines[:2] == ["Keep at most 2 buttons, now 3", "Button 3 URL: enter a link"]
    assert section.buttons_note.winfo_manager() == "pack"

    section.from_model(full())
    assert section.buttons_problem.get() == ""
    assert section.buttons_note.winfo_manager() == ""


def test_the_second_row_can_be_filled_first_and_an_emptied_row_leaves_no_button(
    section: RpcSection,
):
    section.from_model(Presence())

    put(section, "buttons.1.label", "Docs")
    assert section.to_model().buttons == [Button(), Button("Docs")]
    assert problem(section, "buttons.1.url") == "Enter a link"

    put(section, "buttons.1.label", "")
    assert section.to_model().buttons == []


def test_a_new_presence_has_no_marks_until_something_is_typed(section: RpcSection):
    section.from_model(Presence())
    assert not marks(section)
    assert to_fix(section) == {}

    put(section, "details", "Writing tests")
    assert problem(section, "client_id") == "Enter the client ID of an application"


def test_another_favourite_shows_nothing_of_the_previous_one(
    root: tk.Tk, section: RpcSection, state: AppState
):
    section.from_model(full())
    load_names(root, section)
    put(section, "party.size", "12a")
    put(section, "timestamps.start", "2027-")
    put(section, "state_url", "nope")

    state.set_current(Favourite(name="Blank", presence=Presence(client_id=OTHER)))
    section.read()

    defaults = {
        "client_id": OTHER,
        "activity_type": "Playing",
        "status_display": "Name",
        "timestamps.mode": "None",
        "when.rotate": "Takes no turns",
    }
    assert {path: text(section, path) for path in section.fields if text(section, path)} == defaults
    assert not marks(section)
    assert all(not picker.key.values and not picker.notice.get() for picker in section.pickers)
    assert section.to_model() == Presence(client_id=OTHER)


def test_image_names_that_arrive_after_another_favourite_loaded_are_dropped(
    root: tk.Tk, section: RpcSection, listing: Listing
):
    section.from_model(full())
    listing.gate.clear()
    section.pickers[0].load_button.invoke()
    wait(root, lambda: bool(listing.threads))

    section.from_model(full())
    listing.gate.set()
    listing.threads[0].join(5)

    for _ in range(20):
        root.update()
        time.sleep(0.01)

    assert section.pickers[0].key.values == []
    assert section.pickers[0].notice.get() == ""


def test_image_names_are_dropped_only_when_the_client_id_changes(root: tk.Tk, section: RpcSection):
    section.from_model(full())
    load_names(root, section)

    put(section, "details", "Edited")
    put(section, "client_id", f"{CLIENT} ")
    assert all(picker.key.values == [f"art of {CLIENT}"] for picker in section.pickers)

    put(section, "client_id", OTHER)
    assert all(picker.key.values == [] for picker in section.pickers)


def test_the_form_opens_on_the_first_of_six_pages(section: RpcSection):
    assert [item.key for item in section.rail.items] == list(PAGES)
    assert list(section.pages) == list(PAGES)
    assert section.rail.selected == "application"
    assert open_pages(section) == ["application"]


@pytest.mark.parametrize("key", PAGES)
def test_choosing_a_page_in_the_rail_shows_only_that_page(section: RpcSection, key: str):
    section.rail.on_select(key)

    assert section.rail.selected == key
    assert open_pages(section) == [key]


def test_another_favourite_keeps_the_open_page(section: RpcSection, state: AppState):
    section.open_page("time")

    state.set_current(Favourite(name="Other", presence=full()))
    section.read()

    assert section.rail.selected == "time"
    assert open_pages(section) == ["time"]


def test_the_rail_sums_up_every_page(section: RpcSection):
    section.from_model(full())
    assert summaries(section) == {
        "application": "Studio",
        "text": "Writing tests, In a party",
        "images": "logo, badge",
        "party": "2 of 5",
        "time": "Custom",
        "buttons": "Repo, Docs",
        "when": "Never",
    }

    section.from_model(Presence(client_id=CLIENT, when=When("blender", "", "02:00", rotate=True)))
    assert summaries(section)["when"] == "blender, 00:00 - 02:00, Takes turns"

    section.from_model(Presence(client_id=CLIENT))
    assert summaries(section) == {
        "application": "No name yet",
        "text": "No lines",
        "images": "No images",
        "party": "Not shown",
        "time": "None",
        "buttons": "No buttons",
        "when": "Never",
    }


def test_the_conditions_are_edited_like_the_other_fields(state: AppState, section: RpcSection):
    section.fields["when.program"].variable.set("blender")
    section.fields["when.start"].variable.set("9:00")
    section.fields["when.rotate"].variable.set("Takes turns with the others")

    assert state.current.presence.when == When("blender", "9:00", rotate=True)
    assert section.fields["when.start"].problem.get() == "Write a time of day as HH:MM"

    section.fields["when.start"].variable.set("09:00")
    assert not section.fields["when.start"].problem.get()


def test_the_rail_shows_values_with_line_breaks_on_one_line(section: RpcSection):
    section.from_model(Presence(client_id=CLIENT, details=" one\ntwo ", state="  "))

    assert summaries(section)["text"] == "one two"


def test_problems_on_closed_pages_reach_the_rail_until_they_are_fixed(section: RpcSection):
    section.from_model(full())
    assert to_fix(section) == {}

    put(section, "details", "x")
    put(section, "state_url", "nope")
    put(section, "large_image.url", "nope")
    put(section, "party.size", "6")
    put(section, "timestamps.start", "2027-")
    put(section, "buttons.1.url", "")
    assert to_fix(section) == {
        "text": "To fix: 2",
        "images": "To fix: 1",
        "party": "To fix: 1",
        "time": "To fix: 1",
        "buttons": "To fix: 1",
    }

    put(section, "party.size", "2")
    put(section, "timestamps.mode", MODES[TimestampMode.NONE])
    assert set(to_fix(section)) == {"text", "images", "buttons"}


def test_problems_of_buttons_without_a_row_reach_the_rail(section: RpcSection):
    buttons = [Button(f"B{i}", "https://example.com") for i in range(3)]
    section.from_model(Presence(client_id=CLIENT, buttons=buttons))

    assert to_fix(section) == {"buttons": "To fix: 1"}


def test_opening_a_page_starts_at_its_top(root: tk.Tk, section: RpcSection):
    root.geometry("540x200")
    root.deiconify()
    section.open_page("text")
    root.update()
    section.scroll.canvas.yview_moveto(1)
    assert section.scroll.canvas.yview()[0] > 0

    section.open_page("images")
    root.update()

    assert section.scroll.canvas.yview()[0] == 0


def test_focusing_any_field_scrolls_it_into_view(root: tk.Tk, section: RpcSection):
    section.from_model(full())
    root.geometry("540x260")
    root.deiconify()
    root.update()
    canvas = section.scroll.canvas

    for path in [*section.fields, *reversed(section.fields)]:
        field = section.fields[path]
        section.open_page(next(key for key, page in section.pages.items() if inside(field, page)))
        root.update()
        field.entry.event_generate("<FocusIn>")
        root.update()
        top = field.winfo_rooty() - canvas.winfo_rooty()

        assert top >= -1, path
        assert top + field.winfo_height() <= canvas.winfo_height() + 1, path
