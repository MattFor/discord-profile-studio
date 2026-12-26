import gc
import json
import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

import httpx
import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.gui import tokens as tokens_module
from discord_profile_studio.gui.editor.fields import LabelledEntry
from discord_profile_studio.gui.editor.sections.widgets import (
    NO_DATA,
    NO_ID,
    UNUSABLE,
    WidgetsSection,
)
from discord_profile_studio.gui.editor.widget_design import DesignForm
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tokens import TokenAccess
from discord_profile_studio.models import Favourite, FieldType, Widget, WidgetField
from discord_profile_studio.widgets.api import API, authorize_url, portal_url, token_account
from discord_profile_studio.widgets.config import read_config
from discord_profile_studio.widgets.design import design, statistics
from tests.conftest import (
    WIDGET_APP,
    WIDGET_CONFIG,
    WIDGET_OWNER,
    WIDGET_TOKEN,
    FakeDiscord,
    FakePortal,
    MemoryStore,
)

pytestmark = pytest.mark.gui

CONFIG_URL = f"{API}/applications/{WIDGET_APP}/widget-configs"
PROFILE_URL = f"{API}/applications/{WIDGET_APP}/users/{WIDGET_OWNER}/identities/0/profile"
UNSENDABLE_SECRET = "abcdefgh\u200bijklmnop"


@pytest.fixture(autouse=True)
def collected() -> Iterator[None]:
    gc.collect()
    gc.disable()
    yield
    gc.enable()
    gc.collect()


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    tokens = MemoryStore()
    monkeypatch.setattr(tokens_module, "open_store", lambda: tokens)
    return tokens


@pytest.fixture
def section(root: tk.Tk, state: AppState, tokens: MemoryStore) -> WidgetsSection:
    assert tokens
    section = WidgetsSection(root, state)
    section.build()
    section.build_actions(root).pack(side="bottom", fill="x")
    section.pack(fill="both", expand=True)
    return section


def settle(root: tk.Tk, section: WidgetsSection) -> None:
    deadline = time.monotonic() + 5

    while section.busy:
        assert time.monotonic() < deadline, "the background call never finished"
        root.update()
        time.sleep(0.01)


def filled(state: AppState, level: str = "7") -> None:
    fields = [
        WidgetField("rank", FieldType.TEXT, "Gold"),
        WidgetField("level", FieldType.NUMBER, level),
        WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png"),
    ]
    state.current.widgets = [Widget(WIDGET_APP, "Stats", fields)]


def three(state: AppState) -> None:
    state.current.widgets = [
        Widget("1", "One", [WidgetField("a", FieldType.TEXT, "x")]),
        Widget("2", "Two", [WidgetField("b", FieldType.TEXT, "y")]),
        Widget("3", "Three", [WidgetField("c", FieldType.TEXT, "z")]),
    ]


def open_title(section: WidgetsSection) -> str:
    items = {item.key: item.title for item in section.rail.items}
    return items[section.rail.selected or ""]


def right_edge(widget: tk.Misc) -> int:
    return widget.winfo_rootx() + widget.winfo_width()


def fits(button: ttk.Button) -> bool:
    row = button.master
    return button.winfo_width() == button.winfo_reqwidth() and right_edge(button) <= right_edge(row)


def enabled(control: ttk.Button) -> bool:
    return control.instate(["!disabled"])


@pytest.fixture
def shown(root: tk.Tk) -> tk.Tk:
    root.deiconify()
    root.update()
    return root


def test_build_shows_the_current_favourites_widgets(section: WidgetsSection, state: AppState):
    assert section.to_model() == state.current.widgets
    assert section.cards[0].entries["level"].variable.get() == "42"


def test_building_never_marks_the_favourite_unsaved(section: WidgetsSection, state: AppState):
    assert section
    assert state.dirty is False


def test_editing_a_value_writes_it_to_the_state(section: WidgetsSection, state: AppState):
    seen: list[str] = []
    state.subscribe(lambda favourite: seen.append(favourite.widgets[0].fields[0].value))

    section.cards[0].entries["level"].variable.set("43")

    assert state.current.widgets[0].fields[0].value == "43"
    assert state.dirty is True
    assert seen == ["43"]


def test_a_long_value_is_kept_whole(section: WidgetsSection, state: AppState):
    url = "https://cdn.example.com/" + "a" * 600 + ".png"
    state.current.widgets = [Widget("1", "Art", [WidgetField("cover", FieldType.IMAGE, url)])]

    section.read()

    assert section.to_model()[0].fields[0].value == url


@pytest.mark.parametrize(
    ("kind", "value", "shown"),
    [
        (FieldType.NUMBER, "lots", "Expected a number"),
        (FieldType.NUMBER, "  ", "No value yet"),
        (FieldType.IMAGE, "ftp://example.com/a.png", "Expected an image URL"),
        (FieldType.IMAGE, "https://", "Expected an image URL"),
        (FieldType.TEXT, "", "No value yet"),
        (FieldType.NUMBER, "1e3", ""),
        (FieldType.IMAGE, "https://example.com/a.png", ""),
    ],
)
def test_each_field_shows_its_problem_as_it_is_typed(
    section: WidgetsSection,
    state: AppState,
    kind: FieldType,
    value: str,
    shown: str,
):
    state.current.widgets = [Widget("1", "Stats", [WidgetField("value", kind, "x")])]
    section.read()
    entry = section.cards[0].entries["value"]

    entry.variable.set(value)

    assert entry.problem.get() == shown
    assert entry.note.winfo_manager() == ("grid" if shown else "")
    assert entry.entry.instate(["invalid"]) is bool(shown)


def test_a_problem_clears_once_the_value_is_fixed(section: WidgetsSection):
    entry = section.cards[0].entries["level"]
    entry.variable.set("lots")

    entry.variable.set("7")

    assert entry.problem.get() == ""
    assert entry.note.winfo_manager() == ""


def test_stored_values_are_checked_when_the_favourite_loads(
    section: WidgetsSection,
    state: AppState,
):
    filled(state, level="lots")

    section.read()

    assert section.cards[0].entries["level"].problem.get() == "Expected a number"
    assert section.cards[0].entries["rank"].problem.get() == ""


def test_remove_widget_drops_it_from_the_state(section: WidgetsSection, state: AppState):
    section.remove_widget(0)

    assert state.current.widgets == []
    assert section.cards == []
    assert open_title(section) == "Add widget"


def test_a_favourite_without_widgets_says_how_to_add_one(
    section: WidgetsSection,
    state: AppState,
):
    state.current.widgets = []

    section.read()

    assert section.empty.winfo_manager() == "pack"
    assert "Add widget" in section.empty.cget("text")


def test_the_empty_state_goes_once_a_widget_is_there(section: WidgetsSection, state: AppState):
    state.current.widgets = []
    section.read()
    filled(state)

    section.read()

    assert section.empty.winfo_manager() == ""


def test_a_widget_without_user_data_says_so(section: WidgetsSection, state: AppState):
    state.current.widgets = [Widget("1", "Clock")]

    section.read()

    labels = [
        child.cget("text")
        for child in section.cards[0].frame.winfo_children()
        if isinstance(child, ttk.Label)
    ]
    assert NO_DATA in labels
    assert section.rail.items[0].summary == "Nothing to fill in"


def test_moving_a_widget_reorders_the_favourite(section: WidgetsSection, state: AppState):
    three(state)
    section.read()

    section.move(0, 1)

    assert [widget.name for widget in state.current.widgets] == ["Two", "One", "Three"]
    assert state.dirty is True


def test_moving_past_either_end_changes_nothing(section: WidgetsSection, state: AppState):
    three(state)
    section.read()

    section.move(0, -1)
    section.move(2, 1)

    assert [widget.name for widget in section.to_model()] == ["One", "Two", "Three"]
    assert state.dirty is False


def test_only_moves_that_can_happen_are_enabled(section: WidgetsSection, state: AppState):
    three(state)
    section.read()

    section.move(2, -1)

    assert [(enabled(card.up), enabled(card.down)) for card in section.cards] == [
        (False, True),
        (True, True),
        (True, False),
    ]


@pytest.mark.parametrize(
    ("stacked", "cells"), [(False, [(0, 1), (1, 1)]), (True, [(1, 0), (2, 0)])]
)
def test_a_labelled_entry_shows_its_problem_under_the_entry(
    root: tk.Tk,
    *,
    stacked: bool,
    cells: list[tuple[int, int]],
):
    field = LabelledEntry(root, "Level", limit=None, stacked=stacked)
    field.build()
    field.variable.set("x" * 300)

    field.mark("Expected a number")
    marked = [(int(field.entry.grid_info()["row"]), int(field.entry.grid_info()["column"]))]
    marked.append((int(field.note.grid_info()["row"]), int(field.note.grid_info()["column"])))
    invalid = field.entry.instate(["invalid"])
    field.mark(None)

    assert marked == cells
    assert invalid
    assert not field.note.winfo_manager()
    assert not field.entry.instate(["invalid"])
    assert len(field.variable.get()) == 300


def test_tab_goes_from_the_application_id_through_the_ways_to_add(
    shown: tk.Tk,
    section: WidgetsSection,
):
    section.open_page("add")
    shown.update()
    entry = section.application.entry

    assert entry.tk_focusNext() == section.add_button
    assert section.add_button.tk_focusNext() == section.design_button
    assert section.design_button.tk_focusNext() == section.file_button


def test_a_narrow_pane_shortens_the_id_and_keeps_every_button_whole(
    shown: tk.Tk,
    section: WidgetsSection,
):
    shown.geometry("480x700")
    card = section.cards[0]
    shown.update()
    own = [card.up, card.down, card.refresh, card.replace, card.forget, card.remove]
    whole = [fits(button) for button in own]
    remove, replace = card.remove.winfo_y(), card.replace.winfo_y()

    section.open_page("add")
    shown.update()

    assert whole == [True] * 6
    assert remove > replace
    assert fits(section.add_button)
    assert fits(section.file_button)
    entry = section.application.entry
    assert right_edge(entry) <= right_edge(section.scroll.canvas)


def test_buttons_of_a_widget_share_one_line_in_a_wide_pane(
    shown: tk.Tk,
    section: WidgetsSection,
):
    shown.geometry("1000x700")
    shown.update()

    card = section.cards[0]
    assert card.remove.winfo_y() == card.replace.winfo_y()
    assert card.remove.winfo_x() + card.remove.winfo_width() == card.remove.master.winfo_width()


def test_the_rail_lists_every_widget_and_ends_with_add(section: WidgetsSection, state: AppState):
    three(state)
    state.current.widgets[1].fields[0].value = ""
    state.current.widgets[2].name = ""

    section.read()

    assert [(item.title, item.summary, item.problem, item.add) for item in section.rail.items] == [
        ("One", "1 value", False, False),
        ("Two", "1 value to fix", True, False),
        ("Widget", "1 value", False, False),
        ("Add widget", "By application ID", False, True),
    ]


def test_the_rail_follows_a_value_as_it_is_typed(section: WidgetsSection):
    section.cards[0].entries["level"].variable.set("lots")
    wrong = section.rail.items[0]
    section.cards[0].entries["level"].variable.set("7")

    assert (wrong.summary, wrong.problem) == ("1 value to fix", True)
    assert not section.rail.items[0].problem


def test_the_rail_follows_the_new_order_and_the_moved_widget_stays_open(
    section: WidgetsSection,
    state: AppState,
):
    three(state)
    section.read()

    section.move(0, 2)

    assert [item.title for item in section.rail.items] == ["Two", "Three", "One", "Add widget"]
    assert open_title(section) == "One"


def test_only_the_open_widget_is_on_show(section: WidgetsSection, state: AppState):
    three(state)
    section.read()

    section.open_page(section.rail.items[1].key)

    assert section.scroll.inner.pack_slaves() == [section.cards[1].frame]
    assert open_title(section) == "Two"


@pytest.mark.parametrize(("opened", "left"), [(0, "Two"), (1, "Three"), (2, "Two")])
def test_removing_the_open_widget_opens_its_neighbour(
    section: WidgetsSection,
    state: AppState,
    opened: int,
    left: str,
):
    three(state)
    section.read()
    section.open_page(section.rail.items[opened].key)

    section.remove_widget(opened)

    assert open_title(section) == left


def test_reading_again_keeps_the_open_page(section: WidgetsSection, state: AppState):
    three(state)
    section.read()
    section.open_page(section.rail.items[1].key)

    section.read()
    widget = open_title(section)
    section.open_page("add")
    section.read()

    assert widget == "Two"
    assert open_title(section) == "Add widget"


def test_a_favourite_loaded_after_an_empty_one_opens_its_first_widget(
    section: WidgetsSection,
    state: AppState,
):
    state.current.widgets = []
    section.read()
    three(state)

    section.read()

    assert open_title(section) == "One"


def test_on_selected_hears_which_widget_is_open(section: WidgetsSection, state: AppState):
    three(state)
    section.read()
    seen: list[tuple[int | None, list[str]]] = []
    section.on_selected = lambda index: seen.append(
        (index, [widget.name for widget in state.current.widgets])
    )

    section.open_page(section.rail.items[1].key)
    section.move(1, 1)
    section.remove_widget(2)
    section.open_page("add")

    assert seen == [
        (1, ["One", "Two", "Three"]),
        (2, ["One", "Three", "Two"]),
        (1, ["One", "Three"]),
        (None, ["One", "Three"]),
    ]


def test_the_section_works_without_its_actions(
    root: tk.Tk, state: AppState, tokens: MemoryStore, discord: FakeDiscord
):
    assert tokens
    filled(state)
    section = WidgetsSection(root, state)
    section.build()

    section.push()
    settle(root, section)

    assert section.status.get() == "Pushed 1 widget(s) to your profile"
    assert discord.calls


def test_moving_keeps_the_keyboard_in_the_moved_card(
    shown: tk.Tk,
    section: WidgetsSection,
    state: AppState,
):
    three(state)
    section.read()
    section.open_page(section.rail.items[1].key)
    card = section.cards[1]
    card.up.focus_force()
    shown.update()

    card.up.invoke()

    assert section.focus_lastfor() == card.down


@pytest.mark.usefixtures("discord")
def test_add_fetches_the_fields_and_keeps_values_that_fit(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
):
    section.application.variable.set(WIDGET_APP)

    section.fetch()
    settle(root, section)

    fields = state.current.widgets[0].fields
    assert [(field.name, field.value) for field in fields] == [
        ("rank", ""),
        ("level", "42"),
        ("cover", ""),
    ]
    assert section.status.get() == (
        "Updated Stats, 2 value(s) to fill in. "
        "Its widget config is a draft, only the app's developers can see it"
    )
    assert section.application.variable.get() == ""


@pytest.mark.usefixtures("discord")
def test_return_in_the_application_id_adds(
    shown: tk.Tk,
    section: WidgetsSection,
    state: AppState,
):
    state.current.widgets = []
    section.read()
    section.application.variable.set(WIDGET_APP)
    section.application.entry.focus_force()
    shown.update()

    section.application.entry.event_generate("<Return>")
    settle(shown, section)

    assert [widget.name for widget in state.current.widgets] == ["Stats"]
    assert section.status.get().startswith("Added Stats, 3 value(s) to fill in")


def test_refresh_keeps_what_was_typed_while_discord_answered(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
):
    filled(state)
    state.current.widgets[0].fields.append(WidgetField("gone", FieldType.TEXT, "old"))
    section.read()

    section.cards[0].refresh.invoke()
    section.cards[0].entries["level"].variable.set("43")
    settle(root, section)

    assert [(field.name, field.value) for field in state.current.widgets[0].fields] == [
        ("rank", "Gold"),
        ("level", "43"),
        ("cover", "https://example.com/a.png"),
    ]
    assert "dropped 1 value(s) the widget no longer shows" in section.status.get()
    assert [method for method, *_ in discord.calls] == ["GET", "GET"]


def test_a_failed_refresh_loses_nothing(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
):
    discord.routes["GET", CONFIG_URL] = httpx.ConnectError("offline")
    section.cards[0].entries["level"].variable.set("43")

    section.fetch(WIDGET_APP)
    settle(root, section)

    assert section.status.get() == "could not reach Discord: offline"
    assert state.current.widgets[0].fields == [WidgetField("level", FieldType.NUMBER, "43")]
    assert section.cards[0].entries["level"].variable.get() == "43"


@pytest.mark.usefixtures("discord")
def test_controls_are_disabled_while_a_call_runs(root: tk.Tk, section: WidgetsSection):
    card = section.cards[0]

    section.fetch(WIDGET_APP)
    controls = (section.add_button, section.file_button, section.push_button)
    own = (card.refresh, card.replace, card.forget, card.remove)
    busy = [enabled(control) for control in (*controls, *own)]
    typing = card.entries["level"].entry.instate(["!disabled"])
    settle(root, section)

    assert busy == [False] * 7
    assert typing
    assert enabled(section.add_button)
    assert enabled(section.cards[0].refresh)


def test_return_while_a_call_runs_starts_nothing(
    root: tk.Tk,
    section: WidgetsSection,
    discord: FakeDiscord,
):
    section.application.variable.set(WIDGET_APP)
    section.fetch()

    section.fetch()
    section.push()
    settle(root, section)

    assert [url for _, url, *_ in discord.calls] == [f"{API}/oauth2/applications/@me", CONFIG_URL]


@pytest.mark.usefixtures("discord")
def test_add_asks_for_a_missing_bot_token_and_stores_it(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    tokens.tokens.clear()
    mocker.patch.object(simpledialog, "askstring", return_value=" fresh-token ")
    section.application.variable.set(WIDGET_APP)
    changes: list[None] = []
    section.tokens.watch(lambda: changes.append(None))

    section.fetch()
    settle(root, section)

    assert tokens.tokens[token_account(WIDGET_APP)].access_token == "fresh-token"
    assert changes == [None]


def test_add_without_a_token_given_does_nothing(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    discord: FakeDiscord,
    mocker: MockerFixture,
):
    tokens.tokens.clear()
    mocker.patch.object(simpledialog, "askstring", return_value=None)
    section.application.variable.set(WIDGET_APP)

    section.fetch()
    settle(root, section)

    assert discord.calls == []
    assert section.status.get() == ""
    assert section.application.variable.get() == WIDGET_APP


@pytest.mark.usefixtures("discord")
def test_add_refuses_a_token_from_another_application(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    state: AppState,
):
    tokens.tokens[token_account("999")] = tokens.tokens[token_account(WIDGET_APP)]
    section.application.variable.set("999")

    section.fetch()
    settle(root, section)

    assert section.status.get() == f"that bot token belongs to application {WIDGET_APP}"
    assert len(state.current.widgets) == 1


@pytest.mark.usefixtures("discord")
def test_a_widget_fetched_for_one_favourite_never_lands_in_another(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
):
    section.application.variable.set(WIDGET_APP)
    section.fetch()

    other = Favourite(name="Gaming")
    state.set_current(other)
    settle(root, section)

    assert other.widgets == []
    assert state.dirty is False
    assert "add the widget again" in section.status.get()


@pytest.mark.parametrize("typed", ["stats", "", "12²"])
def test_add_wants_a_numeric_application_id(
    section: WidgetsSection,
    discord: FakeDiscord,
    typed: str,
):
    section.application.variable.set(typed)

    section.fetch()

    assert "numeric ID" in section.status.get()
    assert discord.calls == []


def test_one_token_store_serves_every_section(
    root: tk.Tk,
    state: AppState,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    opened: list[MemoryStore] = []

    def open_store() -> MemoryStore:
        opened.append(MemoryStore())
        return opened[-1]

    monkeypatch.setattr(tokens_module, "open_store", open_store)
    mocker.patch.object(messagebox, "askyesno", return_value=True)
    shared = TokenAccess(root)
    sections = [WidgetsSection(root, state, shared) for _ in range(2)]

    for section in sections:
        section.build()
        section.forget_token(0)
        settle(root, section)

    assert len(opened) == 1
    assert [section.status.get() for section in sections] == [
        f"Forgot the bot token of Stats ({WIDGET_APP})",
        f"No bot token is stored for Stats ({WIDGET_APP})",
    ]


def test_a_fetch_waits_for_the_token_store_to_open(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    discord: FakeDiscord,
    monkeypatch: pytest.MonkeyPatch,
):
    gate = threading.Event()
    threads: list[threading.Thread] = []

    def slow() -> MemoryStore:
        threads.append(threading.current_thread())
        gate.wait(5)
        return tokens

    monkeypatch.setattr(tokens_module, "open_store", slow)
    section.application.variable.set(WIDGET_APP)

    section.fetch()
    root.update()
    section.fetch()

    assert section.busy
    assert not enabled(section.add_button)
    gate.set()
    settle(root, section)
    assert [url for _, url, *_ in discord.calls] == [f"{API}/oauth2/applications/@me", CONFIG_URL]
    assert threading.main_thread() not in threads


def test_a_cancelled_passphrase_prompt_stops_quietly(
    section: WidgetsSection,
    discord: FakeDiscord,
    mocker: MockerFixture,
):
    def cancelled(done: Callable[[TokenStore | None], None]) -> None:
        done(None)

    mocker.patch.object(section.tokens, "store", side_effect=cancelled)
    section.application.variable.set(WIDGET_APP)

    section.fetch()

    assert not section.busy
    assert discord.calls == []


def test_push_reports_missing_values_and_sends_nothing(
    root: tk.Tk,
    section: WidgetsSection,
    discord: FakeDiscord,
):
    section.push()
    settle(root, section)

    assert section.status.get().startswith("not pushed, fix these first:")
    assert "Stats: rank: missing" in section.status.get()
    assert all(method != "PATCH" for method, *_ in discord.calls)


def test_push_refuses_an_invalid_value_without_going_online(
    shown: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
):
    filled(state, level="lots")
    state.current.widgets.insert(0, Widget("1", "Fine"))
    section.read()
    shown.update()

    section.push()

    assert section.status.get() == (
        "not pushed, fix these first:\nStats: level: expected a number, got 'lots'"
    )
    assert discord.calls == []
    assert not section.busy
    assert open_title(section) == "Stats"
    assert section.focus_lastfor() == section.cards[1].entries["level"].entry


def test_a_long_refusal_is_cut_short(section: WidgetsSection, state: AppState):
    state.current.widgets = [
        Widget(str(n), f"W{n}", [WidgetField("a", FieldType.TEXT)]) for n in range(1, 7)
    ]
    section.read()

    section.push()

    assert section.status.get().splitlines() == [
        "not pushed, fix these first:",
        "W1: a: no value yet",
        "W2: a: no value yet",
        "and 4 more",
    ]


def test_push_sends_every_widget(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
):
    filled(state)
    section.read()

    section.push()
    settle(root, section)

    assert section.status.get() == "Pushed 1 widget(s) to your profile"
    assert [method for method, *_ in discord.calls].count("PATCH") == 1


def test_push_without_a_bot_token_says_how_to_store_one(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    tokens: MemoryStore,
    discord: FakeDiscord,
):
    tokens.tokens.clear()
    filled(state)
    section.read()

    section.push()
    settle(root, section)

    assert section.status.get() == (
        f"no bot token for application {WIDGET_APP}, store one with Replace bot token"
    )
    assert discord.calls == []


def test_unexpected_errors_never_show_a_secret(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    mocker.patch.object(tokens, "get", side_effect=RuntimeError("token=abcdefghijkl"))
    section.application.variable.set(WIDGET_APP)

    section.fetch()
    settle(root, section)

    assert section.status.get() == "Unexpected error: RuntimeError"


@pytest.fixture
def unsendable(tokens: MemoryStore) -> None:
    token = Token(kind=TokenKind.BOT, access_token=UNSENDABLE_SECRET)
    tokens.tokens[token_account(WIDGET_APP)] = token


@pytest.mark.usefixtures("unsendable")
def test_a_stored_token_no_header_can_carry_is_replaced_without_being_shown(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    discord: FakeDiscord,
    mocker: MockerFixture,
):
    ask = mocker.patch.object(simpledialog, "askstring", side_effect=[None, "new-token"])

    section.fetch(WIDGET_APP)
    settle(root, section)

    assert "Discord does not accept the stored bot token" in ask.call_args.args[1]
    assert UNSENDABLE_SECRET not in ask.call_args.args[1]
    assert UNSENDABLE_SECRET not in section.status.get()
    assert discord.calls == []

    section.fetch(WIDGET_APP)
    settle(root, section)

    assert tokens.tokens[token_account(WIDGET_APP)].access_token == "new-token"


@pytest.mark.usefixtures("unsendable")
def test_pushing_with_a_token_no_header_can_carry_names_the_command_that_replaces_it(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
):
    filled(state)
    section.read()

    section.push()
    settle(root, section)

    assert section.status.get() == (
        f"Discord does not accept the bot token of application {WIDGET_APP}, "
        "store a new one with Replace bot token"
    )
    assert discord.calls == []


@pytest.mark.parametrize("secret", ["bad\u200btoken", "bad\ntoken", "bad token"])
def test_a_token_no_header_can_carry_is_asked_for_again_without_a_request(
    root: tk.Tk,
    section: WidgetsSection,
    discord: FakeDiscord,
    mocker: MockerFixture,
    secret: str,
):
    ask = mocker.patch.object(simpledialog, "askstring", side_effect=[secret, None])

    section.fetch("999")
    settle(root, section)

    assert ask.call_args.args[1].startswith(UNUSABLE)
    assert secret not in ask.call_args.args[1]
    assert discord.calls == []


@pytest.fixture
def revoked(monkeypatch: pytest.MonkeyPatch, discord: FakeDiscord) -> None:
    def request(method: str, url: str, **options: Any) -> httpx.Response:
        if options["headers"]["Authorization"] == WIDGET_TOKEN.header:
            return httpx.Response(401, json={"code": 0, "message": "401: Unauthorized"})

        return discord(method, url, **options)

    monkeypatch.setattr(httpx, "request", request)


@pytest.mark.usefixtures("revoked")
def test_adding_with_a_revoked_token_asks_for_a_new_one_and_stores_it(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    ask = mocker.patch.object(simpledialog, "askstring", return_value="new-token")
    state.current.widgets = []
    section.read()
    section.application.variable.set(WIDGET_APP)

    section.fetch()
    settle(root, section)

    ask.assert_called_once()
    assert "Discord does not accept the stored bot token" in ask.call_args.args[1]
    assert tokens.tokens[token_account(WIDGET_APP)].access_token == "new-token"
    assert [widget.name for widget in state.current.widgets] == ["Stats"]


@pytest.mark.usefixtures("revoked")
def test_a_revoked_token_stays_stored_when_no_new_one_is_given(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    mocker.patch.object(simpledialog, "askstring", return_value=None)

    section.fetch(WIDGET_APP)
    settle(root, section)

    assert tokens.tokens[token_account(WIDGET_APP)] is WIDGET_TOKEN
    assert section.status.get().startswith("Discord does not accept the stored bot token")


@pytest.mark.usefixtures("revoked")
def test_pushing_with_a_revoked_token_names_the_command_that_replaces_it(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
):
    filled(state)
    section.read()

    section.push()
    settle(root, section)

    assert section.status.get() == (
        f"Discord does not accept the bot token of application {WIDGET_APP}, "
        "store a new one with Replace bot token"
    )


@pytest.mark.usefixtures("discord")
def test_an_application_id_typed_while_discord_answered_is_kept(
    root: tk.Tk,
    section: WidgetsSection,
):
    section.application.variable.set(WIDGET_APP)
    section.fetch()

    section.application.variable.set("555")
    settle(root, section)

    assert section.status.get().startswith("Updated Stats")
    assert section.application.variable.get() == "555"


@pytest.mark.usefixtures("discord")
def test_replace_token_checks_it_with_discord_then_stores_it(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    mocker.patch.object(simpledialog, "askstring", return_value="new-token")

    section.replace_token(0)
    settle(root, section)

    assert tokens.tokens[token_account(WIDGET_APP)].access_token == "new-token"
    assert section.status.get() == f"Stored the bot token for Stats ({WIDGET_APP}) in memory"


@pytest.mark.usefixtures("discord")
def test_replace_token_refuses_one_from_another_application(
    root: tk.Tk,
    section: WidgetsSection,
    state: AppState,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    old = Token(kind=TokenKind.BOT, access_token="old-token")
    tokens.tokens[token_account("999")] = old
    state.current.widgets = [Widget("999", "Other")]
    section.read()
    mocker.patch.object(simpledialog, "askstring", return_value="new-token")

    section.replace_token(0)
    settle(root, section)

    assert tokens.tokens[token_account("999")] is old
    assert section.status.get() == f"that bot token belongs to application {WIDGET_APP}"


def test_forget_token_asks_first_then_drops_it(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    ask = mocker.patch.object(messagebox, "askyesno", return_value=True)

    section.forget_token(0)
    settle(root, section)

    ask.assert_called_once()
    assert token_account(WIDGET_APP) not in tokens.tokens
    assert section.status.get() == f"Forgot the bot token of Stats ({WIDGET_APP})"


def test_forget_token_keeps_it_when_declined(
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    mocker.patch.object(messagebox, "askyesno", return_value=False)

    section.forget_token(0)

    assert token_account(WIDGET_APP) in tokens.tokens
    assert not section.busy


def test_forget_token_without_one_stored_says_so(
    root: tk.Tk,
    section: WidgetsSection,
    tokens: MemoryStore,
    mocker: MockerFixture,
):
    tokens.tokens.clear()
    mocker.patch.object(messagebox, "askyesno", return_value=True)

    section.forget_token(0)
    settle(root, section)

    assert section.status.get() == f"No bot token is stored for Stats ({WIDGET_APP})"


def sample_file(tmp_path: Path, *entries: object) -> Path:
    path = tmp_path / "sample.json"
    path.write_text(json.dumps({"data": {"dynamic": list(entries)}}), encoding="utf-8")
    return path


def test_add_from_sample_needs_no_network(
    section: WidgetsSection,
    state: AppState,
    discord: FakeDiscord,
    tmp_path: Path,
    mocker: MockerFixture,
):
    path = sample_file(
        tmp_path,
        {"name": "rank", "type": 1, "value": "Gold"},
        {"name": "level", "type": 2, "value": 7},
        {"name": "cover", "type": 3, "value": {"url": "https://example.com/a.png"}},
    )
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(path))
    section.application.variable.set("555")

    section.add_file()

    added = state.current.widgets[1]
    assert added.application_id == "555"
    assert [(field.name, field.kind, field.value) for field in added.fields] == [
        ("rank", FieldType.TEXT, "Gold"),
        ("level", FieldType.NUMBER, "7"),
        ("cover", FieldType.IMAGE, "https://example.com/a.png"),
    ]
    assert section.status.get() == "Added Widget (555) from sample.json"
    assert discord.calls == []


def test_a_sample_fills_an_existing_widget_where_it_fits(
    section: WidgetsSection,
    state: AppState,
    tmp_path: Path,
    mocker: MockerFixture,
):
    filled(state)
    section.read()
    path = sample_file(
        tmp_path,
        {"name": "level", "type": 2, "value": 9},
        {"name": "rank", "type": 2, "value": 1},
        {"name": "extra", "type": 1, "value": "x"},
    )
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(path))
    section.application.variable.set(WIDGET_APP)

    section.add_file()

    assert [(field.name, field.value) for field in state.current.widgets[0].fields] == [
        ("rank", "Gold"),
        ("level", "9"),
        ("cover", "https://example.com/a.png"),
    ]
    assert section.status.get() == f"Updated Stats ({WIDGET_APP}) from sample.json"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"{", "sample.json: not valid JSON: "),
        (b"{}", "sample.json: expected a copied widget config or sample data"),
        (b'{"data": {}}', "sample.json: sample data: "),
        (b'{"surfaces": 5}', "sample.json: widget config: surfaces is not an object"),
        (b"\xff\xfe\x00", "cannot read sample.json: "),
    ],
)
def test_a_broken_sample_changes_nothing(
    section: WidgetsSection,
    tmp_path: Path,
    mocker: MockerFixture,
    content: bytes,
    message: str,
):
    path = tmp_path / "sample.json"
    path.write_bytes(content)
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(path))
    section.application.variable.set("555")

    section.add_file()

    assert section.status.get().startswith(message)
    assert len(section.state_store.current.widgets) == 1
    assert section.state_store.dirty is False


def test_a_cancelled_sample_dialog_changes_nothing(
    section: WidgetsSection,
    state: AppState,
    mocker: MockerFixture,
):
    mocker.patch.object(filedialog, "askopenfilename", return_value="")
    section.application.variable.set("555")

    section.add_file()

    assert len(state.current.widgets) == 1
    assert section.application.variable.get() == "555"


def test_a_sample_picked_for_one_favourite_never_lands_in_another(
    section: WidgetsSection,
    state: AppState,
    tmp_path: Path,
    mocker: MockerFixture,
):
    path = sample_file(tmp_path, {"name": "rank", "type": 1, "value": "Gold"})
    other = Favourite(name="Gaming")

    def pick(**_: object) -> str:
        state.set_current(other)
        return str(path)

    mocker.patch.object(filedialog, "askopenfilename", side_effect=pick)
    section.application.variable.set("555")

    section.add_file()

    assert other.widgets == []
    assert state.dirty is False
    assert "add the file again" in section.status.get()


def config_file(folder: Path) -> Path:
    path = folder / "widget.json"
    path.write_text(json.dumps({"_type": "discord-widget", "version": 2, **WIDGET_CONFIG}))
    return path


def test_a_copied_config_adds_the_widget_with_its_layout(
    section: WidgetsSection,
    state: AppState,
    tmp_path: Path,
    mocker: MockerFixture,
):
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(config_file(tmp_path)))
    section.application.variable.set("555")

    section.add_file()

    widget = state.current.widgets[-1]
    assert (widget.application_id, widget.name) == ("555", "Season stats")
    assert [field.name for field in widget.fields] == ["rank", "level", "cover"]
    assert list(widget.surfaces) == ["widget_top", "widget_bottom", "add_widget_preview"]
    assert section.status.get() == (
        "Added Season stats (555) from widget.json, 3 value(s) to fill in"
    )


def test_a_copied_config_keeps_the_values_that_fit_and_counts_the_rest(
    section: WidgetsSection,
    state: AppState,
    tmp_path: Path,
    mocker: MockerFixture,
):
    filled(state)
    state.current.widgets[0].fields.append(WidgetField("gone", FieldType.TEXT, "x"))
    section.read()
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(config_file(tmp_path)))
    section.application.variable.set(WIDGET_APP)

    section.add_file()

    widget = state.current.widgets[0]
    assert widget.name == "Stats"
    assert [field.value for field in widget.fields] == ["Gold", "7", "https://example.com/a.png"]
    assert section.status.get() == (
        f"Updated Stats ({WIDGET_APP}) from widget.json, "
        "dropped 1 value(s) the widget no longer shows"
    )


def profile(*entries: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, json={"username": None, "data": {"dynamic": list(entries)}})


def test_load_values_fills_in_what_discord_stores(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    discord.routes["GET", PROFILE_URL] = profile(
        {"name": "level", "type": 2, "value": 99}, {"name": "other", "type": 1, "value": "x"}
    )

    section.cards[0].pull.invoke()
    assert not enabled(section.cards[0].pull)
    settle(root, section)

    assert [field.value for field in state.current.widgets[0].fields] == [
        "Gold",
        "99",
        "https://example.com/a.png",
    ]
    assert section.status.get() == f"Filled in 1 value(s) of Stats ({WIDGET_APP})"
    assert state.dirty is True


def test_load_values_changes_nothing_when_discord_stores_none(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    discord.routes["GET", PROFILE_URL] = httpx.Response(404, json={"message": "Unknown"})

    section.pull(0)
    settle(root, section)

    assert section.status.get() == f"Discord stores no values for Stats ({WIDGET_APP})"
    assert state.dirty is False


def test_load_values_never_lands_in_another_favourite(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    discord.routes["GET", PROFILE_URL] = profile({"name": "level", "type": 2, "value": 99})

    section.pull(0)
    other = Favourite(name="Gaming")
    state.set_current(other)
    section.read()
    settle(root, section)

    assert other.widgets == []
    assert "load the values again" in section.status.get()


def test_load_values_with_a_revoked_token_asks_for_a_new_one(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    discord.routes["GET", f"{API}/oauth2/applications/@me"] = httpx.Response(
        401, json={"code": 0, "message": "401: Unauthorized"}
    )

    section.pull(0)
    settle(root, section)

    assert "store a new one with Replace bot token" in section.status.get()


def press(section: WidgetsSection, text: str) -> None:
    rows = section.cards[0].frame.winfo_children()
    children = [child for row in rows for child in row.winfo_children()]
    buttons = [child for child in children if isinstance(child, ttk.Button)]
    next(button for button in buttons if button.cget("text") == text).invoke()


def test_the_pages_of_an_app_open_in_the_browser(
    section: WidgetsSection, state: AppState, mocker: MockerFixture
):
    filled(state)
    section.read()
    browser = mocker.patch("webbrowser.open", return_value=True)

    press(section, "Open portal...")
    press(section, "Authorise app...")

    addresses = [call.args[0] for call in browser.call_args_list]
    assert addresses == [portal_url(WIDGET_APP), authorize_url(WIDGET_APP)]
    assert section.status.get() == ""


def test_a_page_that_no_browser_opens_is_shown_as_an_address(
    section: WidgetsSection, state: AppState, mocker: MockerFixture
):
    filled(state)
    section.read()
    mocker.patch("webbrowser.open", return_value=False)

    press(section, "Open portal...")

    assert portal_url(WIDGET_APP) in section.status.get()


def test_an_optional_field_says_so_and_may_stay_empty(section: WidgetsSection, state: AppState):
    fields = [WidgetField("played", FieldType.DURATION, "", optional=True)]
    state.current.widgets = [Widget("1", "Stats", fields)]
    section.read()
    entry = section.cards[0].entries["played"]

    assert entry.label == "played (duration, optional)"
    assert entry.problem.get() == ""

    entry.variable.set("soon")

    assert entry.problem.get() == "Expected a duration like 6h 30m"
    assert section.to_model()[0].fields == [
        WidgetField("played", FieldType.DURATION, "soon", optional=True)
    ]


def test_a_file_without_fields_keeps_the_stored_values(
    section: WidgetsSection, state: AppState, tmp_path: Path, mocker: MockerFixture
):
    filled(state)
    section.read()
    path = tmp_path / "widget.json"
    path.write_text('{"surfaces": {}}')
    mocker.patch.object(filedialog, "askopenfilename", return_value=str(path))
    section.application.variable.set(WIDGET_APP)

    section.add_file()

    assert "would delete the stored values of: rank, level, cover" in section.status.get()
    assert [field.value for field in state.current.widgets[0].fields][:2] == ["Gold", "7"]
    assert state.dirty is False


def test_a_refresh_without_fields_keeps_the_stored_values(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    discord.routes["GET", CONFIG_URL] = httpx.Response(200, json=[{"config_id": "9"}])

    section.fetch(WIDGET_APP)
    settle(root, section)

    assert "would delete the stored values of: rank, level, cover" in section.status.get()
    assert [field.value for field in state.current.widgets[0].fields][:2] == ["Gold", "7"]
    assert state.dirty is False


def test_a_push_without_widgets_says_what_to_do(section: WidgetsSection, state: AppState):
    state.current.widgets = []
    section.read()

    section.push()

    assert section.status.get() == "Add a widget first"
    assert not section.busy


@pytest.mark.parametrize("typed", ["", "abc", "12 34"])
def test_a_file_needs_an_application_id_first(
    section: WidgetsSection, mocker: MockerFixture, typed: str
):
    dialog = mocker.patch.object(filedialog, "askopenfilename")
    section.application.variable.set(typed)

    section.add_file()

    assert section.status.get() == "Enter the numeric ID of the widget's application"
    dialog.assert_not_called()


# Buttons are off meanwhile, keys and other callers are not
def test_nothing_starts_while_a_call_to_discord_runs(
    root: tk.Tk, section: WidgetsSection, state: AppState, discord: FakeDiscord
):
    filled(state)
    section.read()
    before = list(state.current.widgets)
    section.pull(0)
    assert section.busy

    section.push()
    section.pull(0)
    section.replace_token(0)
    section.forget_token(0)
    section.add_file()
    section.fetch()
    settle(root, section)

    assert state.current.widgets == before
    assert all(method != "PATCH" for method, *_ in discord.calls)


def test_editing_a_value_keeps_the_layout_and_the_icon(section: WidgetsSection, state: AppState):
    surfaces = read_config(WIDGET_CONFIG).surfaces
    state.current.widgets[0].surfaces = surfaces
    state.current.widgets[0].icon = "https://example.com/icon.png"
    section.read()

    section.cards[0].entries["level"].variable.set("43")

    after = state.current.widgets[0]
    assert (after.surfaces, after.icon) == (surfaces, "https://example.com/icon.png")


@pytest.mark.usefixtures("tokens")
@pytest.mark.parametrize(
    ("dialog", "action"),
    [
        ("askopenfilename", lambda section: section.add_file()),
        ("askyesno", lambda section: section.forget_token(0)),
        ("askstring", lambda section: section.replace_token(0)),
    ],
)
def test_every_dialog_is_held_open_by_the_guard(
    root: tk.Tk,
    state: AppState,
    mocker: MockerFixture,
    dialog: str,
    action: Callable[[WidgetsSection], None],
):
    depth = 0
    seen: list[int] = []

    @contextmanager
    def guard() -> Iterator[None]:
        nonlocal depth
        depth += 1
        yield
        depth -= 1

    def answer(*_: object, **__: object) -> None:
        seen.append(depth)

    for module, name in (
        (filedialog, "askopenfilename"),
        (messagebox, "askyesno"),
        (simpledialog, "askstring"),
    ):
        mocker.patch.object(module, name, side_effect=answer if name == dialog else AssertionError)

    section = WidgetsSection(root, state, guard=guard)
    section.build()
    section.application.variable.set("555")

    action(section)
    settle(root, section)

    assert seen == [1]
    assert depth == 0


def designer(section: WidgetsSection) -> DesignForm:
    assert section.designer is not None
    [form] = [child for child in section.designer.winfo_children() if isinstance(child, DesignForm)]
    return form


def made(section: WidgetsSection, *labels: str) -> None:
    section.application.variable.set(WIDGET_APP)
    section.design_new()
    form = designer(section)
    form.name.variable.set("Harbour")

    for label, (entry, _) in zip(labels, form.stats, strict=False):
        entry.variable.set(label)

    form.use()


@pytest.fixture
def empty(section: WidgetsSection, state: AppState) -> WidgetsSection:
    state.current.widgets = []
    section.read()
    return section


def test_a_widget_designed_here_joins_the_favourite(
    empty: WidgetsSection, state: AppState, portal: FakePortal
):
    made(empty, "Wins", "Games")

    [widget] = state.current.widgets
    assert (widget.application_id, widget.name) == (WIDGET_APP, "Harbour")
    assert widget.surfaces == design([("Wins", FieldType.NUMBER), ("Games", FieldType.NUMBER)])
    assert list(empty.cards[0].entries)[3:] == ["stat_wins", "stat_games"]
    assert empty.designer is None
    assert empty.opened is empty.cards[0]
    assert portal.calls == []


def test_a_new_design_starts_from_the_old_one_and_keeps_the_values(
    empty: WidgetsSection, state: AppState
):
    made(empty, "Wins", "Games")
    empty.cards[0].entries["stat_wins"].variable.set("12")
    empty.cards[0].entries["stat_games"].variable.set("30")

    press(empty, "Design...")
    form = designer(empty)
    assert form.name.variable.get() == "Harbour"
    assert [entry.variable.get() for entry, _ in form.stats] == ["Wins", "Games", "", "", "", ""]
    form.stats[1][0].variable.set("Losses")
    form.use()

    values = {field.name: field.value for field in state.current.widgets[0].fields}
    assert values["stat_wins"] == "12"
    assert "stat_games" not in values
    assert "dropped 1 value(s)" in empty.status.get()


def test_the_type_of_a_statistic_is_the_one_that_was_chosen(empty: WidgetsSection, state: AppState):
    empty.application.variable.set(WIDGET_APP)
    empty.design_new()
    form = designer(empty)
    form.name.variable.set("Harbour")
    form.stats[0][0].variable.set("Played")
    form.stats[0][1].variable.set("Duration")
    form.use()

    assert statistics(state.current.widgets[0].surfaces) == [("Played", FieldType.DURATION)]


def test_a_design_needs_an_application_a_name_and_different_labels(
    empty: WidgetsSection, state: AppState
):
    empty.design_new()
    assert empty.designer is None
    assert empty.status.get() == NO_ID

    empty.application.variable.set(WIDGET_APP)
    empty.design_new()
    form = designer(empty)
    form.use()
    assert form.status.get() == "The widget needs a name"

    form.name.variable.set("Harbour")
    form.stats[0][0].variable.set("Wins")
    form.stats[1][0].variable.set("wins")
    form.use()
    assert form.status.get() == "Two statistics are called 'wins'"
    assert state.current.widgets == []


def test_a_design_called_off_leaves_everything_as_it_was(section: WidgetsSection, state: AppState):
    before = state.current.widgets

    press(section, "Design...")
    designer(section).cancelled()

    assert section.designer is None
    assert section.cards[0].frame.winfo_manager()
    assert state.current.widgets == before
    assert not state.dirty


def test_another_favourite_closes_the_design_page(section: WidgetsSection):
    press(section, "Design...")
    section.read()

    assert section.designer is None


def test_a_design_goes_to_discord_and_is_published(
    root: tk.Tk, empty: WidgetsSection, portal: FakePortal, mocker: MockerFixture
):
    ask = mocker.patch.object(messagebox, "askyesno", return_value=True)
    made(empty, "Wins")

    press(empty, "Send layout")
    settle(root, empty)
    settle(root, empty)

    assert portal.writes() == ["POST"]
    assert portal.configs[0]["display_name"] == "Harbour"
    assert "Publish layout shows it to everybody" in empty.status.get()
    assert not ask.called

    press(empty, "Send layout")
    settle(root, empty)
    assert portal.writes() == ["POST"]
    assert "already has this layout" in empty.status.get()

    press(empty, "Publish layout")
    settle(root, empty)
    assert portal.writes() == ["POST", "POST /c1/publish"]
    assert empty.status.get() == "Published the layout Harbour"


@pytest.mark.parametrize("sure", [True, False])
def test_a_layout_on_discord_is_replaced_only_after_a_yes(
    root: tk.Tk, empty: WidgetsSection, portal: FakePortal, mocker: MockerFixture, *, sure: bool
):
    portal.configs = [{**WIDGET_CONFIG, "status": "published"}]
    ask = mocker.patch.object(messagebox, "askyesno", return_value=sure)
    made(empty, "Wins")

    press(empty, "Send layout")
    settle(root, empty)

    assert "it is published" in ask.call_args.args[1]
    assert ask.call_args.kwargs["default"] == "no"
    assert portal.writes() == ([f"PATCH /{WIDGET_CONFIG['config_id']}"] if sure else [])


def test_publishing_called_off_asks_discord_nothing(
    empty: WidgetsSection, portal: FakePortal, mocker: MockerFixture
):
    mocker.patch.object(messagebox, "askyesno", return_value=False)
    made(empty, "Wins")

    press(empty, "Publish layout")

    assert portal.calls == []


def test_a_widget_without_a_layout_says_so_before_the_store_opens(
    section: WidgetsSection, state: AppState, portal: FakePortal
):
    filled(state)
    section.read()

    press(section, "Send layout")

    assert section.status.get().startswith("The widget has no layout")
    assert portal.calls == []


def test_a_refused_layout_shows_the_reason_and_frees_the_buttons(
    root: tk.Tk, empty: WidgetsSection, discord: FakeDiscord
):
    discord.routes["GET", CONFIG_URL] = httpx.Response(200, json=[])
    discord.routes["POST", CONFIG_URL] = httpx.Response(
        403, json={"code": 50001, "message": "Missing Access"}
    )
    made(empty, "Wins")

    press(empty, "Send layout")
    settle(root, empty)

    assert "Missing Access" in empty.status.get()
    assert enabled(empty.cards[0].send)


def test_the_design_page_fits_a_narrow_pane(shown: tk.Tk, empty: WidgetsSection):
    shown.geometry("480x700")
    empty.application.variable.set(WIDGET_APP)
    empty.design_new()
    shown.update()
    form = designer(empty)

    for entry, kind in form.stats:
        assert entry.winfo_width() > kind.winfo_width()
        assert right_edge(entry) <= kind.winfo_rootx()
        assert right_edge(kind) <= right_edge(form)


def test_the_tab_key_brings_the_end_of_the_design_page_into_sight(
    shown: tk.Tk, empty: WidgetsSection
):
    shown.geometry("480x400")
    empty.application.variable.set(WIDGET_APP)
    empty.design_new()
    shown.update()
    finish, canvas = designer(empty).finish, empty.scroll.canvas
    assert finish.winfo_rooty() > canvas.winfo_rooty() + canvas.winfo_height()

    finish.event_generate("<FocusIn>")
    shown.update()

    assert (
        finish.winfo_rooty() + finish.winfo_height() <= canvas.winfo_rooty() + canvas.winfo_height()
    )


def test_the_application_of_a_found_token_is_offered_once(empty: WidgetsSection):
    empty.tokens.found = WIDGET_APP

    empty.event_generate("<Map>")
    assert empty.application.variable.get() == WIDGET_APP

    empty.application.variable.set("")
    empty.event_generate("<Map>")
    assert not empty.application.variable.get()
