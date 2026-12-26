from collections.abc import Callable
from enum import Enum
from pathlib import Path

import typer
from rich.markup import escape

from discord_profile_studio.cli.console import (
    confirm,
    console,
    error,
    fail,
    line,
    print_json,
    success,
    table,
    warning,
)
from discord_profile_studio.cli.options import (
    ACTIVITY_NAME,
    ACTIVITY_TYPE,
    BUTTON1_LABEL,
    BUTTON1_URL,
    BUTTON2_LABEL,
    BUTTON2_URL,
    CLIENT_ID,
    DETAILS,
    DETAILS_URL,
    END,
    JSON_OUTPUT,
    LARGE_IMAGE,
    LARGE_TEXT,
    LARGE_URL,
    NAME,
    PARTY_MAX,
    PARTY_SIZE,
    SMALL_IMAGE,
    SMALL_TEXT,
    SMALL_URL,
    START,
    STATE,
    STATE_URL,
    STATUS_DISPLAY,
    TIMESTAMPS,
    Command,
    word,
    words,
)
from discord_profile_studio.core.entry import parse_number, parse_time
from discord_profile_studio.core.exceptions import (
    FavouriteNotFoundError,
    StorageError,
    ValidationError,
)
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.core.validation import validate_presence
from discord_profile_studio.gui.controller import StudioController, matches
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.models.presence import (
    ActivityType,
    Button,
    Presence,
    StatusDisplay,
    TimestampMode,
)
from discord_profile_studio.storage.document import free_name, from_text, to_text
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import favourite_to_dict

app = typer.Typer(
    no_args_is_help=True,
    help="Save, list and change favourites. A favourite is a named presence with its widgets.",
)

SOURCES = ("customrp", "dps")

type Reader = Callable[[str], object]

# Field path or group of the validation -> the option that sets it
OPTIONS = {
    "client_id": "--client-id",
    "name": "--name",
    "details": "--details",
    "details_url": "--details-url",
    "state": "--state",
    "state_url": "--state-url",
    "large_image.key": "--large-image",
    "large_image.text": "--large-text",
    "large_image.url": "--large-url",
    "small_image.key": "--small-image",
    "small_image.text": "--small-text",
    "small_image.url": "--small-url",
    "party": "--party-size and --party-max",
    "timestamps": "--timestamps, --start and --end",
    "buttons": "--button1-label, --button1-url, --button2-label and --button2-url",
    "buttons.0.label": "--button1-label",
    "buttons.0.url": "--button1-url",
    "buttons.1.label": "--button2-label",
    "buttons.1.url": "--button2-url",
}


def _repository() -> FavouriteRepository:
    return FavouriteRepository(favourites_file())


# The window's own rules for names, copies and imports, without a window
def _controller() -> StudioController:
    return StudioController(AppState(), _repository())


def _dps(path: Path) -> list[Favourite]:
    try:
        return from_text(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as e:
        msg = f"cannot read {path}: {e}"
        raise StorageError(msg) from e
    except StorageError as e:
        msg = f"{path.name}: {e}"
        raise StorageError(msg) from e


def _complete_source(incomplete: str) -> list[str]:
    return [source for source in SOURCES if source.startswith(incomplete)]


@app.command("list", cls=Command, help="List the favourites, sorted like the window lists them.")
def list_favourites(
    query: str | None = typer.Argument(
        None,
        metavar="[QUERY]",
        help="Only the favourites whose name or tags hold every word of QUERY, "
        "like the search box of the window.",
        show_default=False,
    ),
    as_json: bool = JSON_OUTPUT,
) -> None:
    favourites = [
        favourite
        for favourite in _controller().load_favourites()
        if query is None or matches(favourite, query)
    ]

    if as_json:
        print_json([favourite_to_dict(favourite) for favourite in favourites])
        return

    if not favourites:
        line("No favourites saved yet" if query is None else f"No favourites match {query!r}")
        return

    listing = table("Favourites", ["Name", "Details", "State", "Tags", "Updated"])

    for favourite in favourites:
        cells = (
            favourite.name,
            favourite.presence.details,
            favourite.presence.state,
            ", ".join(favourite.tags),
            favourite.updated_at.astimezone().strftime("%Y-%m-%d %H:%M"),
        )

        listing.add_row(*map(escape, cells))

    console.print(listing)


@app.command(cls=Command, help="Print one favourite as JSON, every field included.")
def show(name: str = NAME) -> None:
    print_json(favourite_to_dict(_repository().get(name)))


def _choice[T: Enum](kind: type[T]) -> Callable[[str], T]:
    def read(text: str) -> T:
        wanted = text.strip().lower().replace("_", "-")

        for member in kind:
            if word(member) == wanted:
                return member

        msg = f"expected one of: {words(kind)}"
        raise ValidationError(msg)

    return read


# The stored favourite or a new one, with the call that saves it
def _open(
    repository: FavouriteRepository, name: str
) -> tuple[Favourite, Callable[[Favourite], object]]:
    # Stripped like the window does for a new favourite, an import can store one with spaces
    if name not in {favourite.name for favourite in repository.all()}:
        name = name.strip()

    if not name:
        msg = "a favourite needs a name"
        raise ValidationError(msg)

    try:
        return repository.get(name), repository.update
    except FavouriteNotFoundError:
        return Favourite(name=name), repository.add


def _filled(presence: Presence) -> list[Button]:
    return [button for button in presence.buttons if button.label or button.url]


def _set_buttons(presence: Presence, slots: tuple[tuple[str | None, str | None], ...]) -> None:
    for slot, (label, url) in enumerate(slots):
        if label is not None or url is not None:
            presence.buttons += [Button() for _ in range(slot + 1 - len(presence.buttons))]
            presence.buttons[slot].label = presence.buttons[slot].label if label is None else label
            presence.buttons[slot].url = presence.buttons[slot].url if url is None else url


@app.command(
    cls=Command,
    help="Save a favourite, or change a saved one. "
    "Options left out keep the stored values; a new favourite starts blank.",
)
def save(
    name: str = NAME,
    client_id: str | None = CLIENT_ID,
    details: str | None = DETAILS,
    state: str | None = STATE,
    large_image: str | None = LARGE_IMAGE,
    small_image: str | None = SMALL_IMAGE,
    tag: list[str] | None = typer.Option(
        None,
        "--tag",
        "-t",
        metavar="TAG",
        help="Tag shown under the name in the window and found by its search. "
        "Repeat for several; replaces the stored tags, --tag '' removes them all.",
        show_default=False,
    ),
    activity_name: str | None = ACTIVITY_NAME,
    activity_type: str | None = ACTIVITY_TYPE,
    status_display: str | None = STATUS_DISPLAY,
    details_url: str | None = DETAILS_URL,
    state_url: str | None = STATE_URL,
    large_text: str | None = LARGE_TEXT,
    large_url: str | None = LARGE_URL,
    small_text: str | None = SMALL_TEXT,
    small_url: str | None = SMALL_URL,
    party_size: str | None = PARTY_SIZE,
    party_max: str | None = PARTY_MAX,
    timestamps: str | None = TIMESTAMPS,
    start: str | None = START,
    end: str | None = END,
    button1_label: str | None = BUTTON1_LABEL,
    button1_url: str | None = BUTTON1_URL,
    button2_label: str | None = BUTTON2_LABEL,
    button2_url: str | None = BUTTON2_URL,
) -> None:
    favourite, store = _open(_repository(), name)

    # Options left out keep the stored value
    presence = favourite.presence

    if tag:
        favourite.tags = list(dict.fromkeys(text.strip() for text in tag if text.strip()))

    # The validation paths this call sets; a stored value it leaves alone is not checked
    passed = {
        path
        for path, value in (
            ("client_id", client_id),
            ("details", details),
            ("state", state),
            ("large_image.key", large_image),
            ("small_image.key", small_image),
            ("name", activity_name),
            ("details_url", details_url),
            ("state_url", state_url),
            ("large_image.text", large_text),
            ("large_image.url", large_url),
            ("small_image.text", small_text),
            ("small_image.url", small_url),
            ("party", party_size),
            ("party", party_max),
            ("timestamps", timestamps),
            ("timestamps", start),
            ("timestamps", end),
        )
        if value is not None
    }
    slots = ((button1_label, button1_url), (button2_label, button2_url))

    for slot, pair in enumerate(slots):
        if any(value is not None for value in pair):
            passed |= {f"buttons.{slot}.label", f"buttons.{slot}.url"}

    filled = len(_filled(presence))
    wrong: list[str] = []

    def edit(target: object, field: str, option: str, text: str | None, read: Reader) -> None:
        if text is None:
            return

        try:
            setattr(target, field, read(text))
        except ValidationError as e:
            wrong.append(f"{option}: {e}")

    for target, field, option, text in (
        (presence, "details", "--details", details),
        (presence, "state", "--state", state),
        (presence.large_image, "key", "--large-image", large_image),
        (presence.small_image, "key", "--small-image", small_image),
        (presence, "name", "--name", activity_name),
        (presence, "details_url", "--details-url", details_url),
        (presence, "state_url", "--state-url", state_url),
        (presence.large_image, "text", "--large-text", large_text),
        (presence.large_image, "url", "--large-url", large_url),
        (presence.small_image, "text", "--small-text", small_text),
        (presence.small_image, "url", "--small-url", small_url),
    ):
        edit(target, field, option, text, str)

    edit(presence, "client_id", "--client-id", client_id, str.strip)
    edit(presence, "activity_type", "--type", activity_type, _choice(ActivityType))
    edit(presence, "status_display", "--status-display", status_display, _choice(StatusDisplay))
    edit(presence.party, "size", "--party-size", party_size, parse_number)
    edit(presence.party, "maximum", "--party-max", party_max, parse_number)
    edit(presence.timestamps, "mode", "--timestamps", timestamps, _choice(TimestampMode))
    edit(presence.timestamps, "start", "--start", start, parse_time)
    edit(presence.timestamps, "end", "--end", end, parse_time)

    _set_buttons(presence, slots)

    # A stored extra button stays, only a call that adds one can break the limit
    if len(_filled(presence)) > filled:
        passed.add("buttons")

    for path, problem in validate_presence(presence).items():
        if path in passed and not (path == "client_id" and not presence.client_id):
            wrong.append(f"{OPTIONS[path]}: {problem}")

    if wrong:
        for message in wrong:
            error(message)

        raise typer.Exit(1)

    # After the checks, which know a button by its place. An empty label and link remove it
    if any(value is not None for pair in slots for value in pair):
        presence.buttons = _filled(presence)

    store(favourite)
    success(f"Saved {favourite.name!r}")

    if (start or end) and presence.timestamps.mode is not TimestampMode.CUSTOM:
        warning("--start and --end show nothing without --timestamps custom")


@app.command(cls=Command, help="Rename a favourite.")
def rename(
    name: str = NAME,
    new_name: str = typer.Argument(
        ...,
        metavar="NEW_NAME",
        help="New name; no other favourite may have it.",
        show_default=False,
    ),
) -> None:
    controller = _controller()
    controller.repository.get(name)  # Renaming to the same name must still find the favourite
    renamed = controller.rename(name, new_name)

    success(f"Renamed {name!r} to {renamed!r}")


@app.command(cls=Command, help="Copy a favourite under a new name.")
def duplicate(
    name: str = NAME,
    new_name: str | None = typer.Argument(
        None,
        metavar="[NEW_NAME]",
        help="Name of the copy. Default: the name with a number, like 'Coding (1)'.",
        show_default=False,
    ),
) -> None:
    controller = _controller()

    if new_name is None:
        copy = controller.duplicate(name)
    else:
        controller.select(name)
        copy = controller.save_as(new_name)

    success(f"Duplicated {name!r} as {copy.name!r}")


@app.command(cls=Command, help="Delete a favourite. There is no undo.")
def delete(
    name: str = NAME,
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Delete without asking for confirmation.",
    ),
) -> None:
    repository = _repository()
    repository.get(name)

    if not yes and not confirm(f"Delete {name!r}?"):
        line("Cancelled")
        return

    repository.delete(name)
    success(f"Deleted {name!r}")


@app.command(
    "import",
    cls=Command,
    help="Import favourites from files. Every file is read before any favourite is added, "
    "and a name that is taken gets a number.",
)
def import_(
    paths: list[Path] = typer.Argument(
        ...,
        metavar="PATH...",
        help="CustomRP preset (.crp), CustomRP user.config, or a folder of presets; "
        "with --source dps, a file from dps fav export.",
        show_default=False,
    ),
    source: str = typer.Option(
        "customrp",
        "--source",
        metavar="FORMAT",
        help="Format of the files: customrp or dps.",
        autocompletion=_complete_source,
    ),
) -> None:
    if source not in SOURCES:
        fail(f"unknown source {source!r}, expected one of: {', '.join(SOURCES)}")

    names = _controller().import_customrp(paths) if source == "customrp" else _import_dps(paths)

    for name in names:
        success(f"Imported {name!r}")


def _import_dps(paths: list[Path]) -> list[str]:
    found = [favourite for path in paths for favourite in _dps(path)]

    if not found:
        msg = f"no favourites found in {', '.join(path.name for path in paths)}"
        raise StorageError(msg)

    repository = _repository()
    taken = {favourite.name for favourite in repository.all()}

    for favourite in found:
        favourite.name = free_name(favourite.name, taken)
        taken.add(favourite.name)
        repository.add(favourite)

    return [favourite.name for favourite in found]


@app.command(
    "export",
    cls=Command,
    help="Write a favourite to a file.\n\nThe file is read by dps fav import --source dps.",
)
def export(
    name: str = NAME,
    path: Path = typer.Argument(
        ...,
        metavar="FILE",
        help="File to write, usually ending in .json.",
        show_default=False,
    ),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite FILE if it exists."),
) -> None:
    text = to_text([_repository().get(name)])

    try:
        with path.open("w" if force else "x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    except FileExistsError:
        fail(f"{path} already exists, pass --force to overwrite it")

    success(f"Exported {name!r} to {path}")
