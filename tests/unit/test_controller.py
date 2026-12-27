import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from discord_profile_studio.core.exceptions import (
    FavouriteNotFoundError,
    RpcError,
    StorageError,
    ValidationError,
)
from discord_profile_studio.gui.controller import (
    FavouriteConflictError,
    StudioController,
    matches,
    sort_key,
)
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import Favourite, Presence, Widget
from discord_profile_studio.rpc import background
from discord_profile_studio.rpc.background import WAITING, BackgroundPresence, Shown, Status
from discord_profile_studio.rpc.control import Message
from discord_profile_studio.storage.document import from_text
from discord_profile_studio.storage.repository import FavouriteRepository

FIXTURES = Path(__file__).parent.parent / "fixtures" / "customrp"
NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class FakeChild:
    def __init__(self, *, exits: bool) -> None:
        self.exits = exits
        self.running = not exits

    def wait(self, timeout: float | None = None) -> int:
        if not self.exits:
            command = "dps"
            raise subprocess.TimeoutExpired(command, timeout or 0)

        return 1

    def poll(self) -> int | None:
        return None if self.running else 0


class FakeRunner:
    def __init__(self) -> None:
        self.replies: dict[str, Message | None] = {}
        self.asked: list[Message] = []
        self.started: list[str] = []
        self.child_exits = False
        self.children: list[FakeChild] = []

    def ask(self, message: Message) -> Message | None:
        self.asked.append(message)
        return self.replies.get(str(message["cmd"]))

    def start(self, name: str) -> Any:
        self.started.append(name)
        child = FakeChild(exits=self.child_exits)
        self.children.append(child)
        return child


@pytest.fixture
def repository(store: Path) -> FavouriteRepository:
    return FavouriteRepository(store, clock=lambda: NOW)


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def presence(runner: FakeRunner) -> BackgroundPresence:
    return BackgroundPresence(ask=runner.ask, start=runner.start, startup=0)


@pytest.fixture
def controller(
    state: AppState,
    repository: FavouriteRepository,
    presence: BackgroundPresence,
    favourite: Favourite,
) -> StudioController:
    favourite.presence.client_id = "123456789012345678"
    repository.add(favourite)
    state.set_current(favourite)
    return StudioController(state, repository, presence, clock=lambda: NOW)


def stored(repository: FavouriteRepository) -> list[str]:
    return sorted(favourite.name for favourite in repository.all())


def test_sort_key_ignores_case_and_orders_numbers_by_value():
    names = ["fav 10", "Fav 2", "alpha", "Beta", "fav 1"]

    assert sorted(names, key=sort_key) == ["alpha", "Beta", "fav 1", "Fav 2", "fav 10"]


def test_matches_needs_every_word_in_the_name_or_a_tag():
    favourite = Favourite(name="Late Coding", tags=["Work", "dev"])

    assert matches(favourite, "")
    assert matches(favourite, "coding")
    assert matches(favourite, "late WORK")
    assert not matches(favourite, "late music")


def test_load_favourites_is_sorted(controller: StudioController, repository: FavouriteRepository):
    repository.add(Favourite(name="alpha"))
    repository.add(Favourite(name="Zed"))

    assert [f.name for f in controller.load_favourites()] == ["alpha", "Coding", "Zed"]


def test_select_loads_the_stored_copy(controller: StudioController, state: AppState):
    state.current.presence.details = "unsaved edit"
    state.dirty = True

    favourite = controller.select("Coding")

    assert state.current is favourite
    assert favourite.presence.details == "Writing tests"
    assert not state.dirty


def test_select_of_a_missing_favourite_keeps_the_current_one(
    controller: StudioController,
    state: AppState,
):
    before = state.current

    with pytest.raises(FavouriteNotFoundError):
        controller.select("Missing")

    assert state.current is before


def test_new_starts_blank(controller: StudioController, state: AppState):
    controller.new()

    assert state.current.name == ""
    assert not state.dirty


def test_saving_a_loaded_favourite_writes_it_and_clears_dirty(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    state.current.presence.details = "Edited"
    state.dirty = True

    controller.save_current()

    assert repository.get("Coding").presence.details == "Edited"
    assert not state.dirty


def edit_stored(repository: FavouriteRepository, **parts: Any) -> None:
    repository.update(replace(repository.get("Coding"), **parts))


def test_saving_keeps_stored_changes_to_parts_not_edited_in_the_window(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, presence=Presence(client_id="456"), tags=["night"])
    state.current.widgets[0].fields[0].value = "43"

    saved = controller.save_current()

    assert saved is state.current
    assert saved == repository.get("Coding")
    assert saved.presence.client_id == "456"
    assert saved.tags == ["night"]
    assert saved.widgets[0].fields[0].value == "43"


def test_a_save_after_a_save_keeps_stored_changes_made_in_between(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    state.current.widgets[0].fields[0].value = "43"
    controller.save_current()
    edit_stored(repository, presence=Presence(client_id="456"))
    state.current.widgets[0].fields[0].value = "44"

    controller.save_current()

    assert repository.get("Coding").presence.client_id == "456"
    assert repository.get("Coding").widgets[0].fields[0].value == "44"


def test_a_new_favourite_saved_twice_keeps_stored_changes_made_in_between(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    controller.new()
    controller.save_current("Fresh")
    repository.update(replace(repository.get("Fresh"), presence=Presence(client_id="456")))
    state.current.widgets = [Widget(application_id="1")]

    controller.save_current()

    assert repository.get("Fresh").presence.client_id == "456"
    assert repository.get("Fresh").widgets == [Widget(application_id="1")]


def test_a_save_after_a_rename_keeps_stored_changes(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, presence=Presence(client_id="456"))
    state.current.widgets = []
    controller.rename("Coding", "Hacking")

    controller.save_current()

    assert stored(repository) == ["Hacking"]
    assert repository.get("Hacking").presence.client_id == "456"
    assert repository.get("Hacking").widgets == []


def test_saving_a_part_changed_on_both_sides_is_refused(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, widgets=[Widget(application_id="1")])
    state.current.widgets = [Widget(application_id="2")]
    state.dirty = True

    with pytest.raises(
        FavouriteConflictError, match="'Coding' also changed outside this window: Widgets"
    ):
        controller.save_current()

    assert repository.get("Coding").widgets == [Widget(application_id="1")]
    assert state.current.widgets == [Widget(application_id="2")]
    assert state.dirty


def test_the_same_change_on_both_sides_is_no_conflict(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, widgets=[])
    state.current.widgets = []

    controller.save_current()

    assert repository.get("Coding").widgets == []


def test_an_accepted_overwrite_replaces_only_the_conflicting_part(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, widgets=[], tags=["night"])
    state.current.widgets = [Widget(application_id="2")]

    with pytest.raises(FavouriteConflictError) as refused:
        controller.save_current()

    controller.overwrite(refused.value)
    controller.save_current()

    assert repository.get("Coding").widgets == [Widget(application_id="2")]
    assert repository.get("Coding").tags == ["night"]


def test_a_change_made_after_an_accepted_overwrite_is_a_new_conflict(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    edit_stored(repository, widgets=[])
    state.current.widgets = [Widget(application_id="2")]

    with pytest.raises(FavouriteConflictError) as refused:
        controller.save_current()

    controller.overwrite(refused.value)
    edit_stored(repository, widgets=[Widget(application_id="3")])

    with pytest.raises(FavouriteConflictError):
        controller.save_current()

    assert repository.get("Coding").widgets == [Widget(application_id="3")]


def test_saving_a_new_favourite_needs_a_free_name(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    controller.new()
    state.current.presence.details = "Fresh"

    with pytest.raises(ValidationError, match="needs a name"):
        controller.save_current("  ")

    with pytest.raises(StorageError):
        controller.save_current("Coding")

    assert state.current.name == ""

    saved = controller.save_current(" Fresh ")

    assert saved is state.current
    assert saved.name == "Fresh"
    assert saved.created_at == NOW
    assert repository.get("Fresh").presence.details == "Fresh"


def test_saving_a_favourite_deleted_elsewhere_brings_it_back(
    controller: StudioController,
    repository: FavouriteRepository,
):
    repository.delete("Coding")

    controller.save_current()

    assert stored(repository) == ["Coding"]


def test_save_as_keeps_the_original_and_carries_on_under_the_new_name(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    state.current.presence.details = "Branch"
    state.dirty = True

    controller.save_as("Coding night")

    assert stored(repository) == ["Coding", "Coding night"]
    assert repository.get("Coding").presence.details == "Writing tests"
    assert repository.get("Coding night").presence.details == "Branch"
    assert state.current.name == "Coding night"
    assert not state.dirty


def test_rename_renames_the_loaded_favourite_too(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    seen: list[str] = []
    state.watch(lambda: seen.append(state.current.name))

    assert controller.rename("Coding", " Hacking ") == "Hacking"

    assert stored(repository) == ["Hacking"]
    assert state.current.name == "Hacking"
    assert seen == ["Hacking"]


def test_rename_refuses_an_empty_or_taken_name(
    controller: StudioController,
    repository: FavouriteRepository,
):
    repository.add(Favourite(name="Music"))

    with pytest.raises(ValidationError):
        controller.rename("Coding", " ")

    with pytest.raises(StorageError):
        controller.rename("Coding", "Music")

    assert stored(repository) == ["Coding", "Music"]


def test_rename_to_the_same_name_still_needs_the_favourite(
    controller: StudioController,
    repository: FavouriteRepository,
):
    assert controller.rename("Coding", "Coding") == "Coding"

    with pytest.raises(FavouriteNotFoundError):
        controller.rename("Gone", "Gone")

    assert stored(repository) == ["Coding"]


def test_spawn_keeps_a_name_with_a_leading_dash_from_being_an_option(
    monkeypatch: pytest.MonkeyPatch,
):
    commands: list[list[str]] = []

    def popen(command: list[str], **_: object) -> FakeChild:
        commands.append(command)
        return FakeChild(exits=False)

    monkeypatch.setattr(background.subprocess, "Popen", popen)

    background.spawn("-verbose")

    assert commands[0][-4:] == ["presence", "run", "--", "-verbose"]


def test_duplicate_takes_a_free_name_and_fresh_times(
    controller: StudioController,
    repository: FavouriteRepository,
):
    first = controller.duplicate("Coding")
    second = controller.duplicate("Coding")

    assert (first.name, second.name) == ("Coding (1)", "Coding (2)")
    assert first.created_at == NOW
    assert repository.get("Coding (1)").presence == repository.get("Coding").presence


def test_deleting_the_loaded_favourite_starts_a_blank_one(
    controller: StudioController,
    state: AppState,
    repository: FavouriteRepository,
):
    repository.add(Favourite(name="Music"))

    assert not controller.delete("Music")
    assert state.current.name == "Coding"

    assert controller.delete("Coding")
    assert state.current.name == ""
    assert stored(repository) == []


def test_import_customrp_adds_presets_under_free_names(
    controller: StudioController,
    repository: FavouriteRepository,
):
    preset = FIXTURES / "preset.crp"

    names = controller.import_customrp([preset, preset, FIXTURES / "user.config"])

    assert len(names) == 3
    assert len(set(names)) == 3
    assert stored(repository) == sorted(["Coding", *names])


def test_a_broken_file_imports_nothing(
    controller: StudioController,
    repository: FavouriteRepository,
    tmp_path: Path,
):
    broken = tmp_path / "broken.crp"
    broken.write_text("<Preset", encoding="utf-8")

    with pytest.raises(StorageError):
        controller.import_customrp([FIXTURES / "preset.crp", broken])

    assert stored(repository) == ["Coding"]


def test_an_empty_folder_says_nothing_was_found(controller: StudioController, tmp_path: Path):
    with pytest.raises(StorageError, match="no favourites found"):
        controller.import_customrp([tmp_path])


def test_export_writes_the_stored_favourite(
    controller: StudioController,
    state: AppState,
    tmp_path: Path,
):
    state.current.presence.details = "unsaved"
    path = tmp_path / "coding.json"

    controller.export("Coding", path)

    [exported] = from_text(path.read_text(encoding="utf-8"))
    assert exported.name == "Coding"
    assert exported.presence.details == "Writing tests"


def test_export_to_an_unwritable_place_is_a_storage_error(
    controller: StudioController,
    tmp_path: Path,
):
    with pytest.raises(StorageError, match="cannot write"):
        controller.export("Coding", tmp_path / "missing" / "coding.json")


def test_check_current_needs_a_saved_favourite_without_changes(
    controller: StudioController,
    state: AppState,
):
    assert controller.check_current() == "Coding"

    state.dirty = True
    with pytest.raises(ValidationError, match="save the changes to 'Coding' first"):
        controller.check_current()

    controller.new()
    with pytest.raises(ValidationError, match="save the favourite first"):
        controller.check_current()


def test_show_hands_the_name_to_a_running_presence(
    controller: StudioController,
    runner: FakeRunner,
):
    runner.replies["apply"] = {"name": "Coding"}

    assert controller.apply_current() == Shown("Coding")
    assert runner.asked == [{"cmd": "apply", "name": "Coding"}]
    assert runner.started == []


def test_show_passes_on_the_runner_warning_and_error(
    controller: StudioController,
    runner: FakeRunner,
):
    runner.replies["apply"] = {"name": "Coding", "warning": "Discord is not running"}
    assert controller.show("Coding").warning == "Discord is not running"

    runner.replies["apply"] = {"error": "no favourite named 'Coding'"}
    with pytest.raises(RpcError, match="no favourite named"):
        controller.show("Coding")


def test_show_starts_a_runner_when_none_is_running(
    controller: StudioController,
    presence: BackgroundPresence,
    runner: FakeRunner,
):
    shown = controller.show("Coding")

    assert shown == Shown("Coding", started=True)
    assert runner.started == ["Coding"]
    assert presence.children == runner.children


def test_show_warns_when_a_new_runner_waits_for_discord(
    controller: StudioController,
    runner: FakeRunner,
):
    runner.replies["status"] = {"name": "Coding", "connected": False}

    assert controller.show("Coding") == Shown("Coding", WAITING, started=True)


# Not after the whole start-up time
def test_show_is_done_once_the_new_runner_answers(runner: FakeRunner):
    replies: list[Message | None] = [None, None, {"names": ["Coding"], "connected": True}]
    presence = BackgroundPresence(ask=lambda _: replies.pop(0), start=runner.start, startup=60)

    assert presence.show("Coding") == Shown("Coding", started=True)
    assert replies == []


def test_a_runner_that_stops_at_once_is_an_error(
    controller: StudioController,
    runner: FakeRunner,
):
    runner.child_exits = True

    with pytest.raises(RpcError, match="stopped right away"):
        controller.show("Coding")


@pytest.mark.parametrize(
    ("client_id", "problem"),
    [("", "enter the client ID"), ("123", "expected 17 to 20 digits")],
)
def test_show_needs_a_whole_client_id_and_names_the_tab_to_fix_it_in(
    controller: StudioController,
    repository: FavouriteRepository,
    runner: FakeRunner,
    client_id: str,
    problem: str,
):
    repository.add(Favourite(name="Bare", presence=Presence(client_id=client_id)))

    with pytest.raises(ValidationError, match=f"'Bare'.*Presence tab: {problem}"):
        controller.show("Bare")

    assert runner.asked == []


def test_show_leaves_other_problems_to_discord(
    controller: StudioController,
    repository: FavouriteRepository,
    runner: FakeRunner,
):
    edit_stored(repository, presence=Presence(client_id="123456789012345678", details="x"))

    controller.show("Coding")

    assert runner.started == ["Coding"]


def test_stop_reports_the_names(controller: StudioController, runner: FakeRunner):
    assert controller.stop() == []

    runner.replies["clear"] = {"names": ["Coding", "Music"]}
    assert controller.stop() == ["Coding", "Music"]


@pytest.mark.parametrize("command", ["clear", "status"])
def test_stop_and_status_raise_when_the_runner_replies_with_an_error(
    presence: BackgroundPresence,
    runner: FakeRunner,
    command: str,
):
    runner.replies[command] = {"error": "the running presence did not answer"}
    call = presence.stop if command == "clear" else presence.status

    with pytest.raises(RpcError, match="did not answer"):
        call()


def test_presence_status_reads_the_runner_and_reaps_ended_children(
    controller: StudioController,
    presence: BackgroundPresence,
    runner: FakeRunner,
):
    controller.show("Coding")
    runner.children[0].running = False
    runner.replies["status"] = {"names": ["Coding"], "connected": True}

    assert controller.presence_status() == Status(("Coding",), connected=True)
    assert presence.children == []

    runner.replies["status"] = None
    assert controller.presence_status() is None


def test_without_a_presence_nothing_is_started(
    state: AppState,
    repository: FavouriteRepository,
):
    controller = StudioController(state, repository)

    assert controller.presence_status() is None

    with pytest.raises(RpcError, match="not available"):
        controller.stop()


def test_the_controller_needs_no_tk():
    script = (
        "import sys; import discord_profile_studio.gui.controller; "
        "sys.exit('tkinter' in sys.modules)"
    )

    assert subprocess.run([sys.executable, "-c", script], check=False).returncode == 0  # noqa: S603
