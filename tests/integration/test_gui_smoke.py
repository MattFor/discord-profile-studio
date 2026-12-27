import json
import sys
import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tkinter import TclError, filedialog, messagebox, ttk
from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.gui import app as app_module, layout, theme
from discord_profile_studio.gui.app import ISSUES_URL, TITLE, Application, file_name
from discord_profile_studio.gui.components.accent_dialog import AccentDialog
from discord_profile_studio.gui.controller import StudioController
from discord_profile_studio.gui.editor import asset_picker
from discord_profile_studio.gui.editor.sections.account import AccountSection
from discord_profile_studio.gui.editor.sections.profile import ProfileSection
from discord_profile_studio.gui.editor.sections.rpc import RpcSection
from discord_profile_studio.gui.editor.sections.widgets import WidgetsSection
from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.gui.preview.widget_card import FAILED, LOADING
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tray_bridge import TrayBridge
from discord_profile_studio.models import (
    ActivityType,
    Asset,
    Button,
    Favourite,
    Party,
    Presence,
    Profile,
    TimestampMode,
    Timestamps,
)
from discord_profile_studio.models.presence import When
from discord_profile_studio.players import Status as PlayerStatus, Track
from discord_profile_studio.rpc import background
from discord_profile_studio.rpc.background import BackgroundPresence, Status
from discord_profile_studio.rpc.control import Message
from discord_profile_studio.storage.document import from_text
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import monitors
from tests.conftest import opened

pytestmark = pytest.mark.gui

FIXTURES = Path(__file__).parent.parent / "fixtures" / "customrp"
CLIENT_ID = "123456789012345678"


class FakeRunner:
    def __init__(self) -> None:
        self.replies: dict[str, Message | None] = {}
        self.asked: list[str] = []
        # While set, a status check answers only once the event is set
        self.held: threading.Event | None = None

    def ask(self, message: Message) -> Message | None:
        command = str(message["cmd"])
        self.asked.append(command)
        reply = self.replies.get(command)
        held = self.held

        if command == "status" and held is not None:
            held.wait(5)

        return reply

    def hold_status(self) -> threading.Event:
        self.held = threading.Event()
        return self.held

    def start(self, name: str) -> Any:
        msg = f"a test must not start a presence for {name!r}"
        raise AssertionError(msg)


@pytest.fixture
def repository(store: Path) -> FavouriteRepository:
    return FavouriteRepository(store)


@pytest.fixture
def saved_settings(monkeypatch: pytest.MonkeyPatch) -> list[Settings]:
    saved: list[Settings] = []
    monkeypatch.setattr(config, "load", Settings)
    monkeypatch.setattr(config, "save", saved.append)
    return saved


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def notified() -> list[tuple[str, str]]:
    return []


@pytest.fixture(autouse=True)
def no_image_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ImageStore, "_debounce", lambda _: None)


@pytest.fixture
def make(
    repository: FavouriteRepository,
    runner: FakeRunner,
    notified: list[tuple[str, str]],
    saved_settings: list[Settings],
    tmp_path: Path,
) -> Iterator[Callable[..., Application]]:
    assert saved_settings == []
    made: list[Application] = []

    def build(
        state: AppState | None = None, *, presence: bool = False, draft_file: Path | None = None
    ) -> Application:
        state = state or AppState()
        shown = BackgroundPresence(ask=runner.ask, start=runner.start) if presence else None
        controller = StudioController(state, repository, shown)

        def notify(title: str, message: str) -> bool:
            notified.append((title, message))
            return True

        try:
            opened.append(True)
            instance = Application(
                state,
                controller,
                layout_file=tmp_path / "window.json",
                draft_file=draft_file,
                notify=notify,
            )
        except TclError:
            pytest.skip("no display server available")

        made.append(instance)
        instance.withdraw()
        instance.build()
        return instance

    yield build

    for instance in made:
        if not destroyed(instance):
            instance.destroy()


def destroyed(application: Application) -> bool:
    try:
        application.winfo_exists()
    except TclError:
        return True

    return False


@pytest.fixture
def application(make: Callable[..., Application]) -> Application:
    return make()


def pump(application: Application, done: Callable[[], bool], timeout: float = 3) -> None:
    deadline = time.monotonic() + timeout

    while not done() and time.monotonic() < deadline:
        application.update()
        time.sleep(0.01)

    assert done()


def named(mocker: MockerFixture, answer: str | None) -> Any:
    return mocker.patch.object(app_module, "ask_text", return_value=answer)


def listed(application: Application) -> list[tuple[str, bool]]:
    return [(item.favourite.name, item.selected) for item in application.favourites.items]


def menu_labels(application: Application, name: str) -> list[str]:
    menu = application.header.menus[name]
    last = menu.index("end")
    assert last is not None
    labels = [
        str(menu.entrycget(i, "label")) for i in range(last + 1) if menu.type(i) != "separator"
    ]
    # The lines between groups have none
    return [label for label in labels if label]


def test_window_opens_on_the_presence_tab_before_widgets_and_account(application: Application):
    notebook = application.editor.notebook

    assert [notebook.tab(tab, "text") for tab in notebook.tabs()] == [
        "Presence",
        "Widgets",
        "Profile",
        "Account",
    ]
    assert notebook.index("current") == 0


def test_the_preview_follows_the_selected_editor_tab(application: Application):
    editor = application.editor
    assert application.preview.section is Section.RPC

    editor.notebook.select(editor.sections[Section.ACCOUNT])
    application.update()
    assert application.preview.section is Section.ACCOUNT

    editor.notebook.select(editor.sections[Section.WIDGETS])
    application.update()
    assert application.preview.section is Section.WIDGETS


def test_the_window_stays_invisible_until_it_is_complete(application: Application):
    assert float(application.wm_attributes("-alpha")) == 0

    application.update()

    assert float(application.wm_attributes("-alpha")) == 1


def test_the_other_theme_is_drawn_ahead_once_the_window_is_open(application: Application):
    pump(
        application, lambda: set(ttk.Style(application).theme_names()) >= {"dps-dark", "dps-light"}
    )

    assert theme.current(application) == "dark"


def test_the_favourites_editor_and_preview_sit_side_by_side(application: Application):
    panes = (application.side, application.editor, application.preview.master)

    assert str(application.paned.cget("orient")) == "horizontal"
    assert application.paned.panes() == tuple(str(pane) for pane in panes)
    weights = [application.paned.pane(pane, "weight") for pane in panes]  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    assert weights == [0, 1, 0]


def shown(application: Application) -> None:
    application.deiconify()
    application.geometry("{}x{}".format(*application.minsize()))
    application.update()
    application.fit_panes()
    application.update()


def open_tab(application: Application, section: Section) -> None:
    application.editor.show(section)
    application.update()


def test_the_bottom_row_holds_the_buttons_and_keeps_them_beside_a_long_message(
    make: Callable[..., Application],
):
    application = make(presence=True)
    shown(application)
    pump(application, lambda: application.status.presence.get() == "No presence running")
    buttons = application.status.buttons.winfo_children()
    assert [str(button.cget("text")) for button in buttons] == [
        "Show presence",
        "Stop",
        "Save as...",
        "Save",
    ]
    height = application.status.winfo_height()

    application.report("a long message " * 40, error=True)
    application.update()

    message = application.status.message_label
    assert application.status.winfo_height() == height
    assert application.status.presence_label.winfo_ismapped()
    labels = (message.master, application.status.presence_label, *buttons)
    middles = [label.winfo_rooty() + label.winfo_height() / 2 for label in labels]
    assert max(middles) - min(middles) <= 1
    assert message.winfo_rootx() + message.winfo_width() <= buttons[0].winfo_rootx()
    right = buttons[-1].winfo_rootx() + buttons[-1].winfo_width()
    assert right <= application.winfo_rootx() + application.winfo_width()
    assert application.winfo_children().index(application.status) > (
        application.winfo_children().index(application.paned)
    )


def test_the_form_and_preview_share_their_edges_and_the_list_ends_with_them(
    application: Application,
):
    application.fold(folded=False)
    shown(application)
    form = application.editor.sections[Section.RPC]
    columns = (application.favourites, form, application.preview)

    assert len({column.winfo_rooty() + column.winfo_height() for column in columns}) == 1
    assert form.winfo_rooty() == application.preview.winfo_rooty()


def test_a_section_aside_replaces_the_preview_on_its_tab_without_moving_the_panes(
    make: Callable[..., Application], monkeypatch: pytest.MonkeyPatch
):
    built: list[ttk.Frame] = []

    def build(_: AccountSection, master: tk.Misc) -> ttk.Frame:
        built.append(ttk.Frame(master, width=900, height=60))
        return built[-1]

    monkeypatch.setattr(AccountSection, "build_aside", build)
    monkeypatch.setattr(AccountSection, "build_actions", build)
    application = make()
    shown(application)
    aside, actions = built
    before = (application.paned.sashpos(0), application.paned.sashpos(1), application.minsize())
    assert application.preview.winfo_ismapped()
    assert not aside.winfo_ismapped()

    open_tab(application, Section.ACCOUNT)
    application.fit_panes()
    application.update()

    assert not application.preview.winfo_ismapped()
    assert aside.winfo_ismapped()
    assert actions.winfo_rooty() >= aside.winfo_rooty() + aside.winfo_height()
    assert aside.winfo_width() == application.preview_pane.winfo_width()
    assert aside.winfo_rooty() == application.editor.sections[Section.ACCOUNT].winfo_rooty()
    assert before == (
        application.paned.sashpos(0),
        application.paned.sashpos(1),
        application.minsize(),
    )

    open_tab(application, Section.WIDGETS)

    assert application.preview.winfo_ismapped()
    assert not aside.winfo_ismapped()
    assert not actions.winfo_ismapped()
    assert len(built) == 2


def test_section_actions_sit_under_the_preview(
    make: Callable[..., Application], monkeypatch: pytest.MonkeyPatch
):
    built: list[ttk.Frame] = []

    def build(_: WidgetsSection, master: tk.Misc) -> ttk.Frame:
        built.append(ttk.Frame(master, height=60))
        return built[-1]

    monkeypatch.setattr(WidgetsSection, "build_actions", build)
    application = make()
    shown(application)

    open_tab(application, Section.WIDGETS)

    preview = application.preview
    assert preview.winfo_ismapped()
    assert built[0].winfo_rooty() >= preview.winfo_rooty() + preview.winfo_height()


def test_the_preview_column_follows_the_theme(application: Application):
    for name in ("light", "dark"):
        application.set_theme(name)
        application.update()

        assert (
            str(application.preview.canvas.cget("background"))
            == (theme.palette(name)["background"])
        )


def test_the_menus_hold_file_view_presence_and_help(application: Application):
    names = [name for name in application.header.menus if name != "Window"]
    assert names == ["File", "Edit", "View", "Presence", "Help"]

    if not application.aqua:
        shown = [button.cget("text") for button in application.header.buttons]
        assert shown == ["New favourite", *names]

    file = menu_labels(application, "File")
    assert file[:-1] == [
        *("New", "Open", "Save", "Save as...", "Revert to saved..."),
        *("Rename...", "Duplicate", "Delete", "Import...", "Export...", "Settings"),
    ]
    assert menu_labels(application, "Presence") == [
        "Show",
        "Stop",
        "Switch automatically",
        "Length of a turn",
        "Music from players",
        "Discord client",
    ]

    if sys.platform not in {"darwin", "win32"}:
        assert file[-1] == "Quit"


def test_the_help_menu_opens_the_guide_the_issues_and_ko_fi(
    application: Application, monkeypatch: pytest.MonkeyPatch
):
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or len(opened) < 2)
    menu = application.header.menus["Help"]

    if application.aqua:
        application.tk.call("tk::mac::ShowHelp")
    else:
        menu.invoke("User guide")

    assert application.guide is not None
    assert application.guide.winfo_exists()
    menu.invoke("Report a problem")
    menu.invoke("Support MattFor on Ko-fi")

    assert opened == [ISSUES_URL, "https://ko-fi.com/mattfor"]
    assert "https://ko-fi.com/mattfor" in application.status.message.get()


def test_an_empty_store_lists_no_favourites(application: Application):
    assert listed(application) == []
    assert application.title() == f"New favourite - {TITLE}"


def test_loading_a_favourite_marks_it_and_fills_the_editor(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    application.list_favourites()

    application.favourites.activate(application.favourites.items[0])

    section = application.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)
    assert application.state_store.current == favourite
    assert section.to_model() == favourite.widgets
    assert listed(application) == [("Coding", True), ("Gaming", False)]


def test_edits_to_a_loaded_favourite_stay_out_of_the_list(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.list_favourites()
    application.load("Coding")

    application.state_store.current.widgets.clear()

    assert application.favourites.items[0].favourite.widgets == favourite.widgets


# macOS marks unsaved changes in the close button, the others in the title
def unsaved(application: Application, name: str) -> bool:
    if application.aqua:
        return bool(application.wm_attributes("-modified")) and application.title() == (
            f"{name} - {TITLE}"
        )

    return application.title() == f"*{name} - {TITLE}"


def test_the_title_shows_the_name_and_unsaved_changes(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.load("Coding")
    assert application.title() == f"Coding - {TITLE}"

    application.state_store.dirty = True

    assert unsaved(application, "Coding")


@pytest.mark.parametrize(
    "case",
    [
        pytest.param((None, "Coding"), id="cancel-keeps"),
        pytest.param((False, "Gaming"), id="no-drops"),
        pytest.param((True, "Gaming"), id="yes-saves"),
    ],
)
def test_loading_asks_about_unsaved_changes(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    case: tuple[bool | None, str],
):
    answer, loaded = case
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    application.list_favourites()
    application.load("Coding")
    application.state_store.current.tags = ["edited"]
    application.state_store.dirty = True
    ask = mocker.patch.object(messagebox, "askyesnocancel", return_value=answer)

    application.load("Gaming")

    ask.assert_called_once()
    assert application.state_store.current.name == loaded
    assert (repository.get("Coding").tags == ["edited"]) is (answer is True)


def test_a_preloaded_favourite_shows_as_selected(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    state = AppState()
    state.set_current(repository.get("Coding"))

    preloaded = make(state)

    assert listed(preloaded) == [("Coding", True)]
    section = preloaded.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)
    assert section.to_model() == favourite.widgets


def test_an_unreadable_store_reports_in_the_status_bar(application: Application, store: Path):
    store.write_text("not json", encoding="utf-8")

    application.list_favourites()

    assert "not valid json" in application.message.get().casefold()
    assert application.status.error


@pytest.mark.parametrize("action", ["load", "duplicate", "delete", "export"])
def test_an_entry_deleted_by_the_command_line_is_named_and_changes_nothing(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
    tmp_path: Path,
    action: str,
):
    repository.add(Favourite(name="Coding"))
    repository.add(Favourite(name="Gaming"))
    application.list_favourites()
    application.load("Gaming")
    repository.delete("Coding")
    mocker.patch.object(messagebox, "askyesno", return_value=True)
    target = tmp_path / "out.json"
    mocker.patch.object(filedialog, "asksaveasfilename", return_value=str(target))

    getattr(application, action)("Coding")

    assert application.message.get() == "No favourite named 'Coding'"
    assert application.status.error
    assert application.title() == f"Gaming - {TITLE}"
    assert [favourite.name for favourite in repository.all()] == ["Gaming"]
    assert not target.exists()


def test_new_goes_back_to_a_blank_favourite_that_saves_as_another(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    repository.add(favourite)
    application.load("Coding")

    application.new()
    named(mocker, "Gaming")
    assert application.save()

    assert sorted(saved.name for saved in repository.all()) == ["Coding", "Gaming"]
    assert listed(application) == [("Coding", False), ("Gaming", True)]


def test_a_cancelled_save_leaves_nothing_unsaved(
    application: Application,
    mocker: MockerFixture,
):
    named(mocker, None)

    assert not application.save()

    assert application.state_store.dirty is False


def test_save_names_and_adds_a_new_favourite(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
):
    named(mocker, "Coding")

    assert application.save()

    assert [favourite.name for favourite in repository.all()] == ["Coding"]
    assert application.message.get() == "Saved Coding"
    assert listed(application) == [("Coding", True)]


def test_the_name_prompt_refuses_a_taken_name(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
):
    repository.add(Favourite(name="Coding", tags=["keep"]))
    ask = named(mocker, None)

    application.save()

    check = ask.call_args.args[4]
    assert check("Coding") == "a favourite named 'Coding' already exists"
    assert check("") == "a favourite needs a name"
    assert check("Gaming") is None


def test_saving_a_new_favourite_never_overwrites_an_existing_one(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
):
    repository.add(Favourite(name="Coding", tags=["keep"]))
    mocker.patch.object(application, "_names", return_value=set())
    named(mocker, "Coding")

    assert not application.save()

    assert repository.get("Coding").tags == ["keep"]
    assert "already exists" in application.message.get()
    assert application.state_store.current.name == ""


def test_save_updates_a_loaded_favourite(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.load("Coding")

    application.save()

    assert repository.get("Coding").updated_at > favourite.updated_at
    assert application.message.get() == "Saved Coding"


def presence_section(application: Application) -> RpcSection:
    section = application.editor.sections[Section.RPC]
    assert isinstance(section, RpcSection)
    return section


def type_details(application: Application, value: str) -> RpcSection:
    section = presence_section(application)
    section.fields["details"].variable.set(value)
    return section


def test_a_presence_filled_in_the_window_comes_back_after_saving(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
):
    start = datetime(2026, 1, 31, 18, 30, 5).astimezone()
    expected = Presence(
        client_id=CLIENT_ID,
        name="Studio",
        activity_type=ActivityType.LISTENING,
        details="Writing tests",
        large_image=Asset("logo", "Logo"),
        party=Party(2, 5),
        timestamps=Timestamps(TimestampMode.CUSTOM, start=int(start.timestamp())),
        buttons=[Button("Repo", "https://example.com")],
    )
    typed = {
        "client_id": CLIENT_ID,
        "name": "Studio",
        "activity_type": "Listening to",
        "details": "Writing tests",
        "large_image.key": "logo",
        "large_image.text": "Logo",
        "party.size": "2",
        "party.maximum": "5",
        "timestamps.mode": "Custom",
        "timestamps.start": "2026-01-31 18:30:05",
        "buttons.0.label": "Repo",
        "buttons.0.url": "https://example.com",
    }
    named(mocker, "Fresh")
    section = presence_section(application)

    for path, text in typed.items():
        section.fields[path].variable.set(text)

    assert application.save()
    application.new()
    assert section.to_model() == Presence()
    application.load("Fresh")

    assert repository.get("Fresh").presence == expected
    assert section.to_model() == expected
    assert {path: section.fields[path].variable.get() for path in typed} == typed
    assert not application.state_store.dirty


def type_invalid_start(application: Application) -> RpcSection:
    section = type_details(application, "Edited")
    section.fields["timestamps.mode"].variable.set("Custom")
    section.fields["timestamps.start"].variable.set("2026-12-11 18:30")
    return section


@pytest.mark.parametrize("save_as", [False, True])
def test_saving_names_the_fields_it_left_out_and_keeps_their_text(
    mocker: MockerFixture,
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    *,
    save_as: bool,
):
    repository.add(favourite)
    application.load("Coding")
    section = type_invalid_start(application)
    named(mocker, "Copy")

    if save_as:
        application.save_as()
    else:
        application.save()

    saved = "Saved as Copy" if save_as else "Saved Coding"
    start = section.fields["timestamps.start"]
    assert application.message.get() == (
        f"{saved}. Not saved, because the value is not valid: Time shown, Custom start"
    )
    assert application.status.error
    assert repository.get("Copy" if save_as else "Coding").presence.details == "Edited"
    assert start.variable.get() == "2026-12-11 18:30"
    assert start.problem.get()
    assert application.state_store.dirty

    section.fields["party.size"].variable.set("12a")
    application.save()
    assert application.message.get().endswith(
        "Not saved, because the value is not valid: Size, Time shown, Custom start"
    )

    start.variable.set("2026-12-11 18:30:00")
    section.fields["party.size"].variable.set("")
    application.save()
    assert not application.status.error
    assert not application.state_store.dirty


def type_each(section: RpcSection, path: str, *texts: str) -> None:
    for text in texts:
        section.fields[path].variable.set(text)


@pytest.mark.parametrize("save_as", [False, True])
def test_a_half_typed_number_is_not_saved_over_the_stored_one(
    mocker: MockerFixture,
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    *,
    save_as: bool,
):
    favourite.presence.party = Party(12, 20)
    repository.add(favourite)
    application.load("Coding")
    section = presence_section(application)
    type_each(section, "party.size", "1", "1x")
    named(mocker, "Copy")

    if save_as:
        application.save_as()
    else:
        application.save()

    assert repository.get("Copy" if save_as else "Coding").presence.party == Party(12, 20)
    assert application.message.get().endswith("Not saved, because the value is not valid: Size")
    assert section.fields["party.size"].variable.get() == "1x"
    assert section.to_model().party.size == 1


def test_a_half_typed_time_is_not_saved_over_the_stored_one(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    stored = int(datetime(2026, 1, 31, 18, 30, 5).astimezone().timestamp())
    favourite.presence.timestamps = Timestamps(TimestampMode.CUSTOM, start=stored)
    repository.add(favourite)
    application.load("Coding")
    type_each(
        presence_section(application),
        "timestamps.start",
        "2026-02-01 10:00:00",
        "2026-02-01 10:00:0",
    )

    application.save()

    assert repository.get("Coding").presence.timestamps.start == stored
    assert application.status.error


def test_a_field_left_out_keeps_the_value_it_was_last_saved_with(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    favourite.presence.party = Party(12, 20)
    repository.add(favourite)
    application.load("Coding")
    section = presence_section(application)
    type_each(section, "party.size", "5")
    application.save()
    type_each(section, "party.size", "56")
    type_each(section, "party.size", "56x")

    application.save()

    assert repository.get("Coding").presence.party.size == 5
    assert application.status.error


def test_saving_ignores_an_invalid_custom_time_while_it_is_disabled(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    application.load("Coding")
    type_invalid_start(application).fields["timestamps.mode"].variable.set("None")

    application.save()

    assert application.message.get() == "Saved Coding"
    assert not application.status.error
    assert not application.state_store.dirty


def test_an_invalid_text_stays_when_saving_brings_in_stored_changes(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    application.load("Coding")
    section = type_invalid_start(application)
    stored = repository.get("Coding")
    stored.widgets = []
    repository.update(stored)

    application.save()

    assert application.state_store.current.widgets == []
    assert section.fields["timestamps.start"].variable.get() == "2026-12-11 18:30"
    assert section.fields["timestamps.start"].problem.get()
    assert application.status.error


@pytest.mark.parametrize("leaving", ["load", "new", "quit"])
def test_leaving_an_invalid_text_stays_after_save_and_goes_after_discard(
    mocker: MockerFixture,
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    leaving: str,
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    application.load("Coding")
    section = type_invalid_start(application)
    left = mocker.Mock()
    application.on_quit = left
    ask = mocker.patch.object(messagebox, "askyesnocancel", return_value=True)
    leave = {
        "load": lambda: application.load("Gaming"),
        "new": application.new,
        "quit": application.request_quit,
    }[leaving]

    for asked in (1, 2):
        leave()

        assert ask.call_count == asked
        assert application.state_store.current.name == "Coding"
        assert section.fields["timestamps.start"].variable.get() == "2026-12-11 18:30"
        assert application.status.error
        left.assert_not_called()

    ask.return_value = False
    leave()

    assert ask.call_count == 3
    assert left.called is (leaving == "quit")
    assert (application.state_store.current.name == "Coding") is (leaving == "quit")


@pytest.mark.parametrize("answer", [False, True])
def test_saving_asks_before_overwriting_a_presence_changed_on_both_sides(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    answer: bool,  # noqa: FBT001
):
    repository.add(favourite)
    application.load("Coding")
    outside = repository.get("Coding")
    outside.presence.details = "From outside"
    repository.update(outside)
    section = type_details(application, "From the window")
    ask = mocker.patch.object(messagebox, "askyesno", return_value=answer)

    assert application.save() is answer

    ask.assert_called_once()
    kept = "From the window" if answer else "From outside"
    assert repository.get("Coding").presence.details == kept
    assert section.fields["details"].variable.get() == "From the window"
    assert application.state_store.dirty is not answer


def test_an_accepted_overwrite_keeps_the_stored_value_of_a_field_left_out(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    favourite.presence.party = Party(12, 20)
    repository.add(favourite)
    application.load("Coding")
    outside = repository.get("Coding")
    outside.presence.party.size = 15
    repository.update(outside)
    section = type_details(application, "From the window")
    type_each(section, "party.size", "1", "1x")
    mocker.patch.object(messagebox, "askyesno", return_value=True)

    application.save()

    saved = repository.get("Coding").presence
    assert (saved.details, saved.party) == ("From the window", Party(15, 20))
    assert application.message.get().endswith("Not saved, because the value is not valid: Size")


def test_loading_the_image_names_retries_a_failed_name_in_the_preview(
    application: Application, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(asset_picker, "application_assets", lambda _: {"logo": "1"})
    monkeypatch.setattr(asset_picker, "forget_assets", lambda: None)
    images = application.preview.images
    section = presence_section(application)
    section.fields["client_id"].variable.set(CLIENT_ID)
    section.fields["large_image.key"].variable.set("logo")
    canvas = application.preview.canvas

    def shown() -> list[str]:
        return [
            " ".join(canvas.itemcget(item, "text").split())
            for item in canvas.find_all()
            if canvas.type(item) == "text"
        ]

    images.failed = dict.fromkeys(images.wanted, time.monotonic())
    application.preview.refresh(application.state_store.previewed)
    assert FAILED in shown()

    section.pickers[0].load_button.invoke()
    pump(application, lambda: section.pickers[0].notice.get() == "Image names loaded: 1")

    assert images.failed == {}
    assert LOADING in shown()


def type_level(application: Application, value: str) -> WidgetsSection:
    section = application.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)
    section.cards[0].entries["level"].variable.set(value)
    return section


def test_the_preview_selects_the_widget_open_in_the_editor(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    favourite.widgets = [*favourite.widgets, replace(favourite.widgets[0], name="Second")]
    repository.add(favourite)
    application.load("Coding")
    section = application.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)

    assert application.preview.selected == 0

    section.open_page(str(section.cards[1].frame))

    assert application.preview.selected == 1

    application.new()

    assert application.preview.selected is None


def test_a_preloaded_favourite_has_its_open_widget_selected_in_the_preview(
    make: Callable[..., Application], favourite: Favourite
):
    state = AppState()
    state.current = favourite

    assert make(state).preview.selected == 0


def test_saving_a_widget_edit_keeps_a_client_id_stored_since_loading(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.load("Coding")
    outside = repository.get("Coding")
    outside.presence.client_id = "456"
    repository.update(outside)
    type_level(application, "43")

    assert application.save()

    assert repository.get("Coding").presence.client_id == "456"
    assert repository.get("Coding").widgets[0].fields[0].value == "43"
    assert application.state_store.current == repository.get("Coding")


def test_saving_shows_widgets_stored_since_loading(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.load("Coding")
    outside = repository.get("Coding")
    outside.widgets[0].fields[0].value = "50"
    repository.update(outside)

    assert application.save()
    assert application.save()

    section = application.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)
    assert section.cards[0].entries["level"].variable.get() == "50"
    assert repository.get("Coding").widgets[0].fields[0].value == "50"
    assert not application.state_store.dirty


@pytest.mark.parametrize("answer", [False, True])
def test_saving_asks_before_overwriting_widgets_changed_on_both_sides(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    answer: bool,  # noqa: FBT001
):
    repository.add(favourite)
    application.load("Coding")
    outside = repository.get("Coding")
    outside.widgets[0].fields[0].value = "50"
    repository.update(outside)
    section = type_level(application, "43")
    ask = mocker.patch.object(messagebox, "askyesno", return_value=answer)

    assert application.save() is answer

    ask.assert_called_once()
    assert repository.get("Coding").widgets[0].fields[0].value == ("43" if answer else "50")
    assert section.cards[0].entries["level"].variable.get() == "43"
    assert application.state_store.dirty is not answer


def test_save_as_offers_a_free_name_and_keeps_the_original(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    repository.add(favourite)
    application.load("Coding")
    ask = named(mocker, "Coding night")

    application.save_as()

    assert ask.call_args.args[3] == "Coding (1)"
    assert sorted(f.name for f in repository.all()) == ["Coding", "Coding night"]
    assert application.title() == f"Coding night - {TITLE}"


def test_a_save_as_called_off_or_refused_keeps_the_original_with_its_changes(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    repository.add(favourite)
    application.load("Coding")
    type_details(application, "Reading")
    ask = named(mocker, None)

    application.save_as()
    assert unsaved(application, "Coding")

    # The command line takes the name while the question is open
    def taken(*_: object) -> str:
        repository.add(Favourite(name="Gaming"))
        return "Gaming"

    ask.side_effect = taken
    application.save_as()

    assert application.message.get() == "A favourite named 'Gaming' already exists"
    assert unsaved(application, "Coding")
    assert repository.get("Gaming").presence == Presence()


def test_rename_updates_the_list_and_the_title(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.load("Coding")

    assert application.rename("Coding", "Hacking")

    assert listed(application) == [("Hacking", True)]
    assert application.title() == f"Hacking - {TITLE}"
    assert not application.rename("Hacking", "")
    assert application.status.error


def test_delete_asks_first_and_clears_the_loaded_favourite(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    repository.add(favourite)
    application.list_favourites()
    application.load("Coding")
    ask = mocker.patch.object(messagebox, "askyesno")

    application.delete("Coding")

    assert listed(application) == []
    assert application.state_store.current.name == ""
    assert application.message.get().startswith("Deleted Coding, ")
    ask.assert_not_called()

    application.undo()

    assert listed(application) == [("Coding", True)]
    assert repository.get("Coding") == favourite
    assert not application.state_store.dirty
    assert application.message.get() == "Brought back Coding"


def test_undo_brings_a_deleted_favourite_back_with_its_unsaved_changes(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    application.load("Coding")
    type_details(application, "Reading")

    # Another one than the open one
    application.delete("Gaming")
    assert unsaved(application, "Coding")
    application.undo()
    assert {name for name, _ in listed(application)} == {"Coding", "Gaming"}
    assert unsaved(application, "Coding")

    application.delete("Coding")
    application.undo()
    assert unsaved(application, "Coding")
    assert application.state_store.current.presence.details == "Reading"
    assert repository.get("Coding") == favourite

    # Then the edit from before the deletion
    application.undo()
    assert application.state_store.current.presence == favourite.presence
    assert not application.state_store.dirty


def test_an_edit_after_a_deletion_is_undone_first(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    application.load("Coding")
    application.delete("Gaming")
    type_details(application, "Reading")

    application.undo()
    assert application.state_store.current.presence == favourite.presence
    assert [name for name, _ in listed(application)] == ["Coding"]

    application.undo()
    assert [name for name, _ in listed(application)] == ["Coding", "Gaming"]
    application.undo()
    assert application.message.get() == "There is nothing to undo"


def test_a_profile_is_saved_and_undone_with_the_favourite(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    application.load("Coding")
    section = application.editor.sections[Section.PROFILE]
    assert isinstance(section, ProfileSection)

    section.fields["display_name"].variable.set("Owl")
    assert unsaved(application, "Coding")
    application.save()
    assert repository.get("Coding").profile == Profile("Owl")
    assert repository.get("Coding").presence == favourite.presence

    application.undo()
    assert section.fields["display_name"].variable.get() == ""
    assert str(application.editor.notebook.select()) == str(section)


def test_use_this_profile_does_only_what_the_favourite_holds(
    application: Application, favourite: Favourite, monkeypatch: pytest.MonkeyPatch
):
    done: list[str] = []
    monkeypatch.setattr(application, "show_presence", lambda: done.append("presence"))
    monkeypatch.setattr(WidgetsSection, "push", lambda _: done.append("widgets"))
    section = application.editor.sections[Section.PROFILE]
    assert isinstance(section, ProfileSection)

    for client_id, widgets, expected in (
        ("123456789012345678", favourite.widgets, ["presence", "widgets"]),
        ("123456789012345678", [], ["presence"]),
        ("", favourite.widgets, ["widgets"]),
        ("", [], []),
    ):
        done.clear()
        application.state_store.set_current(Favourite("Coding", Presence(client_id), widgets))
        section.use()

        assert done == expected
        assert section.rail.selected == "copy"


def test_the_presence_switches_while_the_entry_is_on(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
    saved_settings: list[Settings],
):
    application = make(presence=True)
    application.set_switching(on=True)
    assert application.message.get().startswith("No favourite has a condition yet")

    favourite.presence.when = When(start="00:00")
    repository.add(favourite)
    runner.replies["apply"] = {"name": "Coding"}
    application.set_switching(on=True)
    pump(application, lambda: application.message.get() == "Switched to Coding")
    assert "apply" in runner.asked

    application.set_switching(on=False)
    assert [settings.switching for settings in saved_settings] == [True, True, False]
    assert application.message.get() == "The studio no longer switches the presence"


def test_another_discord_client_gets_the_running_presence(
    make: Callable[..., Application],
    favourite: Favourite,
    runner: FakeRunner,
    monkeypatch: pytest.MonkeyPatch,
    saved_settings: list[Settings],
):
    favourite.presence.client_id = CLIENT_ID
    monkeypatch.setattr(app_module.ipc, "clients", lambda: [1, 3])
    application = make(presence=True)
    application.controller.repository.add(favourite)
    presence = application.header.menus["Presence"]
    menu = presence.nametowidget(presence.entrycget("Discord client", "menu"))
    menu.tk.call(menu.cget("postcommand"))
    assert [str(menu.entrycget(i, "label")) for i in range(3)] == [
        "First that answers",
        "Client 1",
        "Client 3",
    ]

    menu.invoke(2)
    assert application.message.get() == "The next presence goes to the picked Discord client"

    runner.replies |= {"apply": {"name": "Coding"}, "clear": {"names": ["Coding"]}}
    application.presence_status = Status(("Coding",), connected=True)
    menu.invoke(1)
    pump(application, lambda: application.message.get() == "Showing Coding")
    assert [command for command in runner.asked if command != "status"] == ["clear", "apply"]
    assert [settings.discord_client for settings in saved_settings] == [3, 1]


def test_the_music_of_the_players_shows_with_a_favourite(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    monkeypatch: pytest.MonkeyPatch,
    saved_settings: list[Settings],
):
    calls: list[str] = []

    class FakeMusic:
        def __init__(self, _: FavouriteRepository, name: str) -> None:
            self.name = name
            self.status = PlayerStatus(running=True, track=Track("mpv", "Song"), shown=True)

        def start(self) -> None:
            calls.append(f"start {self.name}")

        def stop(self, _: float = 0) -> None:
            calls.append(f"stop {self.name}")

    monkeypatch.setattr(app_module, "PlayerPresence", FakeMusic)
    repository.add(favourite)
    application = make(presence=True)

    application.set_player("Coding")
    application.poll_presence()
    pump(application, lambda: "Song" in application.status.presence.get())

    music = application.music
    assert music is not None
    music.status = PlayerStatus(problem="no player can be read here")
    application.poll_presence()
    pump(application, lambda: application.music is None)
    assert application.message.get() == "No player can be read here"
    assert application.player.get() == ""

    application.set_player("Coding")
    application.set_player("")
    assert calls == ["start Coding", "start Coding", "stop Coding"]
    assert [settings.player for settings in saved_settings] == ["Coding", "Coding", ""]


def test_the_last_presence_comes_back_and_can_be_stopped_at_once(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    background.remember(["Coding", "Other"])
    application = make(presence=True)
    pump(application, lambda: not application.polling)
    runner.replies["apply"] = {"name": "Coding"}
    # No status check answers for the rest of the test
    held = runner.hold_status()
    application.controller.presence = BackgroundPresence(
        ask=lambda m: None if m["cmd"] == "status" else runner.ask(m), start=runner.start
    )

    application.resume_presence()
    pump(application, lambda: application.message.get() == "Showing Coding")

    assert application.status.presence.get() == "Showing Coding, connected to Discord"
    assert application.stop_button.instate(["!disabled"])
    held.set()


def test_nothing_comes_back_beside_a_running_presence_or_after_a_stop(
    make: Callable[..., Application], repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    asked: list[str] = []

    def ask(message: Message) -> Message | None:
        asked.append(str(message["cmd"]))
        return {"names": ["Other"], "connected": True}

    controller = make().controller
    controller.presence = BackgroundPresence(ask=ask)
    assert controller.resume() is None
    assert asked == []

    background.remember(["Coding", "Music"])
    assert controller.resume() is None
    assert asked == ["status"]

    controller.rename("Coding", "Work")
    assert background.last() == ["Work", "Music"]


def test_undo_and_redo_go_through_the_edits(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    application.load("Coding")
    section = application.editor.sections[Section.RPC]
    assert isinstance(section, RpcSection)

    type_details(application, "Reading")
    application.state_store.history.typing = False
    type_details(application, "Reading a book")
    application.editor.show(Section.ACCOUNT)

    application.undo()
    assert section.fields["details"].variable.get() == "Reading"
    assert str(application.editor.notebook.select()) == str(section)
    application.undo()
    assert not application.state_store.dirty
    application.redo()
    application.redo()
    assert section.fields["details"].variable.get() == "Reading a book"
    assert unsaved(application, "Coding")
    application.redo()
    assert application.message.get() == "There is nothing to redo"

    # Still possible after a save
    application.save()
    application.undo()
    assert unsaved(application, "Coding")
    assert section.fields["details"].variable.get() == "Reading"


def test_unsaved_changes_come_back_after_a_crash(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    tmp_path: Path,
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))
    draft = tmp_path / "draft.json"
    first = make(draft_file=draft)
    first.load("Coding")
    type_details(first, "Reading")
    pump(first, draft.exists)
    # Without a question, as when the computer stops
    first.destroy()

    second = make(draft_file=draft)

    assert second.message.get() == "Brought back the unsaved changes to Coding"
    assert unsaved(second, "Coding")
    assert second.state_store.current.presence.details == "Reading"
    second.save()
    assert repository.get("Coding").presence.details == "Reading"
    assert not draft.exists()

    # A new favourite without a name
    second.new()
    type_details(second, "Writing")
    pump(second, draft.exists)
    second.destroy()
    third = make(draft_file=draft)
    assert third.message.get() == "Brought back the unsaved favourite"
    assert third.state_store.current.presence.details == "Writing"
    third.undo()
    assert not third.state_store.dirty
    assert not draft.exists()


def test_a_damaged_draft_opens_the_window_without_it(
    make: Callable[..., Application], tmp_path: Path
):
    draft = tmp_path / "draft.json"
    draft.write_text('{"name": 1}')

    assert not make(draft_file=draft).state_store.dirty


def test_duplicate_adds_a_copy(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.list_favourites()

    application.duplicate("Coding")

    assert listed(application) == [("Coding", False), ("Coding (1)", False)]
    assert application.message.get() == "Duplicated Coding as Coding (1)"


def test_import_customrp_adds_the_chosen_presets(
    application: Application,
    mocker: MockerFixture,
):
    mocker.patch.object(
        filedialog, "askopenfilenames", return_value=(str(FIXTURES / "preset.crp"),)
    )

    application.import_files()

    assert len(application.favourites.items) == 1
    assert application.message.get().startswith("Imported ")


def test_an_import_called_off_or_of_a_broken_file_adds_nothing(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
    tmp_path: Path,
):
    broken = tmp_path / "broken.crp"
    broken.write_text("<Preset", encoding="utf-8")
    ask = mocker.patch.object(filedialog, "askopenfilenames", return_value=())

    application.import_files()
    assert application.message.get() == ""

    ask.return_value = (str(FIXTURES / "preset.crp"), str(broken))
    application.import_files()

    assert "not valid XML" in application.message.get()
    assert application.status.error
    assert repository.all() == []


@pytest.mark.parametrize("file", ["preset.crp", "user.config"])
def test_saving_an_imported_preset_without_edits_changes_only_its_update_time(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
    file: str,
):
    mocker.patch.object(filedialog, "askopenfilenames", return_value=(str(FIXTURES / file),))
    application.import_files()
    (imported,) = repository.all()

    application.load(imported.name)
    application.update()
    assert application.state_store.current == imported
    assert not application.state_store.dirty
    assert application.save()

    (saved,) = repository.all()
    assert saved.updated_at > imported.updated_at
    assert replace(saved, updated_at=imported.updated_at) == imported


def test_export_writes_the_saved_favourite_and_refuses_unsaved_changes(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    tmp_path: Path,
):
    repository.add(favourite)
    application.load("Coding")
    target = tmp_path / "out.json"
    ask = mocker.patch.object(filedialog, "asksaveasfilename", return_value=str(target))

    application.export_current()

    assert ask.call_args.kwargs["initialfile"] == "Coding.json"
    assert [f.name for f in from_text(target.read_text(encoding="utf-8"))] == ["Coding"]

    application.state_store.dirty = True
    application.export_current()

    assert "Save the changes to" in application.message.get()
    ask.assert_called_once()


def test_an_export_called_off_or_to_a_missing_folder_writes_nothing(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    tmp_path: Path,
):
    repository.add(favourite)
    application.load("Coding")
    ask = mocker.patch.object(filedialog, "asksaveasfilename", return_value="")

    application.export_current()
    assert application.message.get() == ""

    target = tmp_path / "gone" / "out.json"
    ask.return_value = str(target)
    application.export_current()

    assert application.message.get().startswith(f"Cannot write {target}")
    assert application.status.error


def test_file_name_drops_characters_no_file_system_takes():
    assert file_name('a/b:c*"d"') == "a_b_c_d_"
    assert file_name("...") == "favourite"


def test_quitting_with_unsaved_changes_asks_and_saves_the_layout(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    tmp_path: Path,
):
    repository.add(favourite)
    application.load("Coding")
    application.state_store.dirty = True
    quit_app = mocker.Mock()
    application.on_quit = quit_app
    ask = mocker.patch.object(messagebox, "askyesnocancel", return_value=None)

    application.request_quit()
    quit_app.assert_not_called()

    ask.return_value = False
    application.request_quit()

    quit_app.assert_called_once()
    saved = json.loads((tmp_path / "window.json").read_text(encoding="utf-8"))
    assert saved["favourites"] == application.wanted[0]


def test_quitting_while_a_dialog_is_open_does_nothing(
    application: Application,
    mocker: MockerFixture,
):
    quit_app = mocker.Mock()
    application.on_quit = quit_app

    with application.dialog():
        application.request_quit()

    quit_app.assert_not_called()


def test_a_second_launch_waits_for_an_open_dialog_and_the_newest_wins(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    repository.add(Favourite(name="Gaming"))

    with application.dialog():
        application.handle_request("Coding")
        application.handle_request("Gaming")

        assert application.pending == ("Gaming",)
        assert application.state_store.current.name == ""

    pump(application, lambda: application.state_store.current.name == "Gaming")
    assert application.pending is None


def test_a_second_launch_waits_out_the_dialog_and_raises_the_window_once(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
):
    repository.add(favourite)
    reveal = mocker.patch.object(application, "reveal")

    with application.dialog():
        application.handle_request("Coding")
        stop = time.monotonic() + 3 * app_module.PENDING_MS / 1000

        while time.monotonic() < stop:
            application.update()
            time.sleep(0.01)

        assert application.state_store.current.name == ""
        reveal.assert_called_once()

    pump(application, lambda: application.state_store.current.name == "Coding")


def test_a_sample_picker_holds_back_a_second_launch_and_quitting(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    tmp_path: Path,
    mocker: MockerFixture,
):
    repository.add(favourite)
    target = application.state_store.current
    quit_app = mocker.Mock()
    application.on_quit = quit_app
    sample = tmp_path / "sample.json"
    sample.write_text(
        json.dumps({"data": {"dynamic": [{"name": "rank", "type": 1, "value": "Gold"}]}}),
        encoding="utf-8",
    )

    def pick(**_: object) -> str:
        application.handle_request("Coding")
        application.request_quit()
        return str(sample)

    mocker.patch.object(filedialog, "askopenfilename", side_effect=pick)
    mocker.patch.object(messagebox, "askyesnocancel", return_value=False)
    section = application.editor.sections[Section.WIDGETS]
    assert isinstance(section, WidgetsSection)
    section.application.variable.set("555")

    section.add_file()

    quit_app.assert_not_called()
    assert application.state_store.current is target
    assert [widget.application_id for widget in target.widgets] == ["555"]
    pump(application, lambda: application.state_store.current.name == "Coding")


@pytest.mark.parametrize("action", ["rename", "duplicate", "delete"])
def test_a_favourite_that_another_program_deleted_leaves_the_list(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
    mocker: MockerFixture,
    action: str,
):
    repository.add(replace(favourite, name="Gone"))
    application.list_favourites()
    assert application.favourites.find("Gone") is not None
    repository.delete("Gone")
    mocker.patch.object(messagebox, "askyesno", return_value=True)

    if action == "rename":
        # True ends the edit in the list, there is no entry left to edit
        assert application.rename("Gone", "Other") is True
    else:
        getattr(application, action)("Gone")

    assert application.favourites.find("Gone") is None
    assert "Gone" in application.message.get()


def test_an_unexpected_error_never_shows_the_token_it_quotes(application: Application):
    secret = "abcdefgh\u200bijklmnop"

    application.fail(UnicodeEncodeError("ascii", secret, 8, 9, "ordinal not in range(128)"))

    assert application.message.get() == "Unexpected error: UnicodeEncodeError"


def test_accelerators_do_nothing_while_a_dialog_is_open(
    application: Application, repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)
    application.load("Coding")
    modifier = "Command" if application.aqua else "Control"
    shown(application)
    application.focus_force()
    application.update()

    with application.dialog():
        application.event_generate(f"<{modifier}-n>")
        assert application.state_store.current.name == "Coding"

    application.event_generate(f"<{modifier}-n>")
    assert application.state_store.current.name == ""


def test_without_a_presence_its_controls_are_disabled(application: Application):
    assert application.show_button.instate(["disabled"])
    assert application.stop_button.instate(["disabled"])
    assert application.status.presence.get() == ""


def test_show_and_stop_go_through_the_background_presence(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    application = make(presence=True)
    application.load("Coding")
    pump(application, lambda: application.status.presence.get() == "No presence running")

    runner.replies["apply"] = {"name": "Coding"}
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application.show_presence()
    pump(application, lambda: application.message.get() == "Showing Coding")
    pump(application, lambda: application.presence_status is not None)

    assert application.status.presence.get() == "Showing Coding, connected to Discord"
    assert application.stop_button.instate(["!disabled"])

    runner.replies["clear"] = {"names": ["Coding"]}
    runner.replies["status"] = None
    application.stop_presence()
    pump(application, lambda: application.message.get() == "Stopped Coding")
    pump(application, lambda: application.presence_status is None)

    assert application.status.presence.get() == "No presence running"


def test_several_presences_are_listed_and_one_of_them_can_be_stopped(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
    monkeypatch: pytest.MonkeyPatch,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    runner.replies["status"] = {"names": ["Radio", "Film", "Chess"], "connected": True}
    application = make(presence=True)
    application.load("Coding")
    pump(application, lambda: application.presence_status is not None)
    assert application.status.presence.get() == "Showing Radio, Film +1, connected to Discord"

    runner.replies["apply"] = {"name": "Coding", "replaced": ["Chess"]}
    runner.replies["status"] = {"names": ["Radio", "Film", "Coding"], "connected": True}
    application.show_presence()
    pump(application, lambda: application.message.get() == "Showing Coding. Stopped Chess")
    assert application.presence_status == Status(("Radio", "Film", "Coding"), connected=True)

    menus: list[tk.Menu] = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_: menus.append(menu))
    application.stop_button.invoke()
    (menu,) = menus
    labels = [menu.entrycget(n, "label") for n in (0, 1, 2, 4)]
    assert labels == ["Radio", "Film", "Coding", "Stop all"]

    asked: list[Message] = []
    controller_ask = runner.ask
    application.controller.presence = BackgroundPresence(
        ask=lambda message: asked.append(message) or controller_ask(message), start=runner.start
    )
    runner.replies["clear"] = {"names": ["Film"]}
    runner.replies["status"] = {"names": ["Radio", "Coding"], "connected": True}
    menu.invoke(1)
    pump(application, lambda: application.message.get() == "Stopped Film")
    assert {"cmd": "clear", "name": "Film"} in asked
    assert application.presence_running
    assert application.status.presence.get() == "Showing Radio, Coding, connected to Discord"


def test_a_presence_that_cannot_be_shown_or_stopped_says_why(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    application = make(presence=True)
    application.load("Coding")

    application.stop_presence()
    pump(application, lambda: application.message.get() == "No presence is running")

    runner.replies["apply"] = {"error": "Discord refused the client ID"}
    application.show_presence()
    pump(application, lambda: application.message.get() == "Discord refused the client ID")

    assert application.status.error
    assert not application.presence_running
    assert application.show_button.instate(["!disabled"])


def test_showing_unsaved_changes_is_refused(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application = make(presence=True)
    application.load("Coding")
    application.state_store.dirty = True

    application.show_presence()

    assert application.message.get() == "Save the changes to 'Coding' first"


def test_a_refused_show_in_a_hidden_window_is_also_notified(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    notified: list[tuple[str, str]],
):
    repository.add(favourite)
    application = make(presence=True)
    application.load("Coding")
    application.state_store.dirty = True

    application.show_presence()
    pump(application, lambda: bool(notified))

    assert application.message.get() == "Save the changes to 'Coding' first"
    assert notified == [(TITLE, "Save the changes to 'Coding' first")]


@pytest.mark.parametrize("action", ["show_presence", "stop_presence"])
def test_a_presence_request_while_busy_is_reported_and_notified_not_dropped(
    make: Callable[..., Application],
    notified: list[tuple[str, str]],
    action: str,
):
    application = make(presence=True)
    application.presence_busy = True

    getattr(application, action)()
    pump(application, lambda: bool(notified))

    assert application.message.get() == app_module.BUSY
    assert notified == [(TITLE, app_module.BUSY)]


# What Python 3.12 raises while an open ttk.Combobox dropdown or a Tk dialog has the focus
def unnamed_focus(application: Application, mocker: MockerFixture) -> None:
    mocker.patch.object(application, "focus_displayof", side_effect=KeyError("popdown"))


@pytest.mark.parametrize("action", ["show_presence", "stop_presence"])
def test_a_refusal_while_a_dropdown_has_the_focus_is_reported_but_not_notified(
    make: Callable[..., Application],
    notified: list[tuple[str, str]],
    mocker: MockerFixture,
    action: str,
):
    application = make(presence=True)
    application.presence_busy = True
    unnamed_focus(application, mocker)
    bridge = TrayBridge(application, list)
    bridge.enqueue(getattr(application, action))

    bridge.poll()
    application.update()

    assert application.message.get() == app_module.BUSY
    assert notified == []


def test_a_presence_lost_while_a_dropdown_has_the_focus_is_reported_and_polling_goes_on(
    make: Callable[..., Application],
    runner: FakeRunner,
    notified: list[tuple[str, str]],
    mocker: MockerFixture,
):
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)
    unnamed_focus(application, mocker)

    runner.replies["status"] = None
    application.poll_presence()
    pump(application, lambda: application.presence_status is None)

    assert application.message.get() == "The presence of Coding stopped"
    assert application.poll_job is not None
    assert notified == []


def test_a_second_tray_toggle_stops_what_the_first_one_showed(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    application = make(presence=True)
    application.load("Coding")
    pump(application, lambda: application.status.presence.get() == "No presence running")
    runner.replies["apply"] = {"name": "Coding"}
    runner.replies["clear"] = {"names": ["Coding"]}
    held = runner.hold_status()
    bridge = TrayBridge(application, list)

    bridge.toggle_presence()
    pump(application, lambda: not application.presence_busy)
    bridge.toggle_presence()
    pump(application, lambda: not application.presence_busy)
    held.set()

    assert [command for command in runner.asked if command != "status"] == ["apply", "clear"]
    assert not application.presence_running


def test_a_status_check_from_before_a_stop_does_not_bring_the_presence_back(
    make: Callable[..., Application],
    runner: FakeRunner,
    mocker: MockerFixture,
):
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)
    held = runner.hold_status()
    application.poll_presence()
    runner.replies["clear"] = {"names": ["Coding"]}
    runner.replies["status"] = None
    application.stop_presence()
    pump(application, lambda: not application.presence_busy)
    shown = mocker.spy(application.status, "set_presence")

    held.set()
    pump(application, lambda: not application.polling and application.poll_job is not None)

    assert application.presence_status is None
    assert [call.args[0] for call in shown.call_args_list] == ["No presence running"]
    assert application.message.get() == "Stopped Coding"


@pytest.mark.parametrize("tray", [False, True])
def test_closing_the_window_leaves_no_timer_behind(
    make: Callable[..., Application],
    runner: FakeRunner,
    *,
    tray: bool,
):
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.poll_job is not None)
    bridge = TrayBridge(application, list)

    if tray:
        bridge.install()

    with application.dialog():
        application.handle_request("Coding")

    application.paned.event_generate("<Configure>")
    application.after(60_000, lambda: None)
    assert application.fit_job is not None

    application.request_quit()

    assert destroyed(application)
    assert bridge.closed is tray
    assert application.tk.eval("after info") == ""


def test_a_presence_lost_elsewhere_is_reported_and_notified(
    make: Callable[..., Application],
    runner: FakeRunner,
    notified: list[tuple[str, str]],
):
    runner.replies["status"] = {"names": ["Coding"], "connected": False}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)
    assert application.status.presence.get() == "Showing Coding, waiting for Discord"

    runner.replies["status"] = None
    application.poll_presence()
    pump(application, lambda: bool(notified))

    assert application.message.get() == "The presence of Coding stopped"
    assert notified == [(TITLE, "The presence of Coding stopped")]


def test_a_failed_status_check_keeps_the_presence_until_it_really_stops(
    make: Callable[..., Application],
    runner: FakeRunner,
    notified: list[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    monkeypatch.setattr(app_module, "PRESENCE_POLL_MS", 10)
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)
    message = application.message.get()

    runner.replies["status"] = {"error": "no answer"}
    pump(application, lambda: caplog.text.count("no answer") >= 2)

    assert application.status.presence.get() == "Showing Coding, connected to Discord"
    assert application.stop_button.instate(["!disabled"])
    assert application.presence_menu.entrycget(1, "state") == "normal"
    assert application.message.get() == message
    assert notified == []

    runner.replies["status"] = None
    pump(application, lambda: bool(notified))

    assert application.message.get() == "The presence of Coding stopped"
    assert application.stop_button.instate(["disabled"])


def test_a_failed_stop_shows_the_error_and_can_be_tried_again(
    make: Callable[..., Application],
    runner: FakeRunner,
    notified: list[tuple[str, str]],
    caplog: pytest.LogCaptureFixture,
):
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)

    runner.replies["clear"] = {"error": "stop refused"}
    runner.replies["status"] = {"error": "no answer"}
    application.stop_presence()
    pump(application, lambda: "no answer" in caplog.text)

    assert application.message.get() == "Stop refused"
    assert application.stop_button.instate(["!disabled"])

    runner.replies["clear"] = {"names": ["Coding"]}
    runner.replies["status"] = None
    application.stop_button.invoke()
    pump(application, lambda: application.message.get() == "Stopped Coding")
    pump(application, lambda: not application.polling and not application.stopping)

    pump(application, lambda: len(notified) == 2)

    assert application.message.get() == "Stopped Coding"
    assert notified == [(TITLE, "Stop refused"), (TITLE, "Stopped Coding")]


def test_a_presence_lost_after_a_failed_stop_is_reported(
    make: Callable[..., Application],
    runner: FakeRunner,
    notified: list[tuple[str, str]],
    caplog: pytest.LogCaptureFixture,
):
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    pump(application, lambda: application.presence_status is not None)

    runner.replies["clear"] = {"error": "stop refused"}
    runner.replies["status"] = {"error": "no answer"}
    application.stop_presence()
    pump(application, lambda: "no answer" in caplog.text and bool(notified))
    assert notified == [(TITLE, "Stop refused")]

    runner.replies["status"] = None
    application.poll_presence()
    pump(application, lambda: len(notified) == 2)

    assert notified[-1] == (TITLE, "The presence of Coding stopped")


def test_a_failed_check_after_a_stop_neither_revives_the_presence_nor_hides_a_later_loss(
    make: Callable[..., Application],
    repository: FavouriteRepository,
    favourite: Favourite,
    runner: FakeRunner,
    caplog: pytest.LogCaptureFixture,
):
    favourite.presence.client_id = CLIENT_ID
    repository.add(favourite)
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application = make(presence=True)
    application.load("Coding")
    pump(application, lambda: application.presence_status is not None)

    runner.replies["clear"] = {"names": ["Coding"]}
    runner.replies["status"] = {"error": "no answer"}
    application.stop_presence()
    pump(application, lambda: "no answer" in caplog.text)

    assert application.message.get() == "Stopped Coding"
    assert application.status.presence.get() == "No presence running"

    runner.replies["apply"] = {"name": "Coding"}
    runner.replies["status"] = {"names": ["Coding"], "connected": True}
    application.show_presence()
    pump(application, lambda: application.presence_status is not None and not application.polling)

    runner.replies["status"] = None
    application.poll_presence()
    pump(application, lambda: application.message.get() == "The presence of Coding stopped")


def test_switching_the_theme_applies_and_saves_it(
    application: Application,
    saved_settings: list[Settings],
):
    application.set_theme("light")

    assert theme.current(application) == "light"
    assert application.theme_name.get() == "light"
    assert [settings.theme for settings in saved_settings] == ["light"]


def test_an_accent_colour_is_used_saved_and_kept_when_the_theme_changes(
    application: Application, saved_settings: list[Settings]
):
    application.set_accent("#ea580c")
    application.set_theme("light")

    assert theme.in_use(application) == ("light", "#ea580c")
    assert [(settings.theme, settings.accent) for settings in saved_settings] == [
        ("dark", "#ea580c"),
        ("light", "#ea580c"),
    ]

    application.set_accent(theme.LIGHT["accent"])

    assert theme.in_use(application) == ("light", "")
    assert saved_settings[-1].accent == ""


def test_the_saved_accent_comes_back(
    make: Callable[..., Application], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(config, "load", lambda: Settings(theme="light", accent="#ea580c"))

    assert theme.in_use(make()) == ("light", "#ea580c")


# The file can be edited by hand
def test_a_wrong_saved_accent_leaves_the_theme_as_it_is(
    make: Callable[..., Application], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(config, "load", lambda: Settings(theme="dark", accent="purple"))

    assert theme.in_use(make()) == ("dark", "")


def test_the_view_menu_opens_the_accent_dialog(
    application: Application, saved_settings: list[Settings], monkeypatch: pytest.MonkeyPatch
):
    def pick(dialog: AccentDialog) -> None:
        dialog.picker.value.set("#EA580C")
        dialog.destroy()

    monkeypatch.setattr(AccentDialog, "show", pick)
    view = application.header.menus["View"]

    view.invoke("Accent colour...")

    assert theme.accent(application) == "#ea580c"
    assert [settings.accent for settings in saved_settings] == ["#ea580c"]


def test_broken_settings_open_the_default_theme_and_a_switch_names_them(
    make: Callable[..., Application], monkeypatch: pytest.MonkeyPatch
):
    def broken() -> Settings:
        msg = "could not read the settings"
        raise ConfigError(msg)

    monkeypatch.setattr(config, "load", broken)
    application = make()
    assert theme.current(application) == theme.DEFAULT

    application.set_theme("light")

    assert theme.current(application) == "light"
    assert application.message.get() == "Could not read the settings"


@pytest.mark.parametrize("maximised", [True, False])
def test_a_window_closed_maximised_opens_maximised(
    make: Callable[..., Application], mocker: MockerFixture, tmp_path: Path, *, maximised: bool
):
    layout.save(tmp_path / "window.json", layout.WindowLayout(maximised=maximised))
    maximise = mocker.patch.object(Application, "_maximise")

    make()

    assert maximise.called is maximised


def drag_sash(application: Application, index: int, by: int) -> None:
    x, y = application.paned.sashpos(index) + 2, application.paned.winfo_height() // 2
    application.paned.event_generate("<ButtonPress-1>", x=x, y=y)
    application.paned.event_generate("<B1-Motion>", x=x + by, y=y)
    application.paned.event_generate("<ButtonRelease-1>", x=x + by, y=y)
    application.update()


def test_the_favourites_start_folded_and_a_button_brings_them_back(application: Application):
    shown(application)
    editor = application.editor.winfo_width()
    assert not application.favourites.winfo_ismapped()
    assert application.paned.sashpos(0) == layout.FOLDED_WIDTH

    application.strip.button.invoke()
    application.update()

    assert application.favourites.winfo_ismapped()
    assert not application.strip.winfo_ismapped()
    assert application.favourites.winfo_width() >= application.minimums[0]
    assert application.editor.winfo_width() < editor


def test_the_view_menu_folds_the_favourites_and_the_choice_stays(make: Callable[..., Application]):
    application = make()
    shown(application)
    view = application.header.menus["View"]
    assert view.entrycget(0, "label") == "Favourites"

    view.invoke(0)
    application.update()
    assert application.favourites.winfo_ismapped()
    application.save_layout()
    application.destroy()

    application = make()
    shown(application)
    assert application.favourites.winfo_ismapped()


def test_folding_takes_the_keyboard_along(application: Application):
    application.fold(folded=False)
    shown(application)
    application.favourites.search.focus_force()
    application.update()

    application.fold(folded=True)
    application.update()
    assert application.focus_lastfor() is application.strip.button

    application.fold(folded=False)
    application.update()
    assert application.focus_lastfor() is application.favourites.search


def test_folded_favourites_can_be_pulled_out_by_their_border(application: Application):
    shown(application)

    drag_sash(application, 0, 60)
    assert application.folded.get()
    assert application.paned.sashpos(0) == layout.FOLDED_WIDTH

    drag_sash(application, 0, 220)
    assert application.favourites.winfo_ismapped()
    assert application.wanted[0] >= layout.FAVOURITES_MIN_WIDTH


def test_dragged_pane_widths_come_back_on_the_next_start(make: Callable[..., Application]):
    application = make()
    application.fold(folded=False)
    shown(application)
    application.geometry("1500x800")
    application.update()
    before = application.paned.sashpos(0)

    drag_sash(application, 0, 40)
    drag_sash(application, 1, -30)

    assert application.paned.sashpos(0) == before + 40
    preview = application.preview_pane.winfo_width()
    application.save_layout()
    application.destroy()

    assert make().wanted == (before + 40, preview)


def test_a_pane_cannot_be_dragged_below_its_minimum(application: Application):
    application.fold(folded=False)
    shown(application)
    application.geometry("1500x800")
    application.update()
    favourites, editor, preview = application.minimums

    drag_sash(application, 0, -1000)
    drag_sash(application, 1, 1000)
    assert application.favourites.winfo_width() >= favourites
    assert application.preview_pane.winfo_width() >= preview

    drag_sash(application, 0, 1400)
    assert application.editor.winfo_width() >= editor


def test_the_saved_layout_comes_back(
    make: Callable[..., Application],
    tmp_path: Path,
):
    layout.save(
        tmp_path / "window.json",
        layout.WindowLayout(width=1400, height=800, folded=False, favourites=260, preview=420),
    )

    application = make()

    if application.winfo_screenwidth() < 1400:
        pytest.skip("needs a screen that the saved window fits on")

    assert application.wanted == (260, 420)
    application.deiconify()
    application.update()
    application.fit_panes()
    application.update()
    total = application.paned.winfo_width()
    assert application.paned.sashpos(0) == 260
    assert total - application.paned.sashpos(1) - application.sash_width() == 420
    width, height = application.minsize()
    assert width == layout.min_width(application.minimums, application.sash_width())
    assert height == layout.MIN_HEIGHT


def test_panes_keep_their_minimums_in_a_small_window(application: Application):
    application.fold(folded=False)
    application.deiconify()
    application.geometry(f"{application.minsize()[0]}x500")
    application.update()
    application.fit_panes()
    application.update()

    total = application.paned.winfo_width()
    sash = application.sash_width()
    first, second = application.paned.sashpos(0), application.paned.sashpos(1)
    favourites, editor, preview = application.minimums

    assert first >= favourites
    assert second - first - sash >= editor - 1
    assert total - second - sash >= preview - 1


def test_the_presence_form_fits_beside_its_rail_at_the_smallest_size(application: Application):
    application.deiconify()
    application.geometry("{}x{}".format(*application.minsize()))
    application.update()
    application.fit_panes()
    application.update()
    section = presence_section(application)
    canvas = section.scroll.canvas
    edge = canvas.winfo_rootx() + canvas.winfo_width()
    controls: list[tk.Misc] = [field.entry for field in section.fields.values()]
    controls += [picker.load_button for picker in section.pickers]
    seen: set[tk.Misc] = set()

    assert section.rail.winfo_width() == section.rail.winfo_reqwidth()

    for key in section.pages:
        section.open_page(key)
        application.update()

        for control in filter(tk.Misc.winfo_ismapped, controls):
            seen.add(control)
            assert control.winfo_width() >= 80, key
            assert control.winfo_rootx() + control.winfo_width() <= edge, key

    assert seen == set(controls)

    section.open_page("text")
    application.update()
    assert canvas.yview()[1] < 1


def test_a_dialog_holding_a_grab_counts_as_modal(
    application: Application,
    repository: FavouriteRepository,
    favourite: Favourite,
):
    repository.add(favourite)
    application.deiconify()
    dialog = tk.Toplevel(application)
    application.update()
    dialog.grab_set()

    try:
        assert application.grabbed() == str(dialog)
        assert application.modal
        application.reveal()
        application.handle_request("Coding")
        assert application.pending == ("Coding",)
    finally:
        dialog.grab_release()
        dialog.destroy()

    assert application.grabbed() == ""
    pump(application, lambda: application.state_store.current.name == "Coding")


def test_hiding_a_maximised_window_to_tray_keeps_maximised_on_quit_and_reveal(
    application: Application,
    mocker: MockerFixture,
    tmp_path: Path,
):
    application.deiconify()
    application.update()
    mocker.patch.object(application, "_maximised", return_value=True)
    maximise = mocker.patch.object(application, "_maximise")
    quit_app = mocker.Mock()
    application.on_quit = quit_app

    application.hide()
    assert application.state() == "withdrawn"

    application.request_quit()
    quit_app.assert_called_once()
    saved = json.loads((tmp_path / "window.json").read_text(encoding="utf-8"))
    assert saved["maximised"] is True

    application.reveal()
    maximise.assert_called_once()


def test_unknown_monitors_fall_back_to_the_primary_screen(
    application: Application, mocker: MockerFixture
):
    mocker.patch.object(monitors, "connected", return_value=[])
    primary = (0, 0, application.winfo_screenwidth(), application.winfo_screenheight())

    assert application._monitors() == [primary]  # pyright: ignore[reportPrivateUsage]
