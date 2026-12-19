from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any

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
)
from discord_profile_studio.cli.options import (
    CLIENT_ID,
    DETAILS,
    JSON_OUTPUT,
    LARGE_IMAGE,
    NAME,
    SMALL_IMAGE,
    STATE,
    Command,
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


def _option(flag: str, metavar: str, help_text: str) -> Any:
    return typer.Option(None, flag, metavar=metavar, help=help_text, show_default=False)


def _word(member: Enum) -> str:
    return member.name.lower().replace("_", "-")


def _words(kind: type[Enum]) -> str:
    return ", ".join(_word(member) for member in kind)


def _choice[T: Enum](kind: type[T]) -> Callable[[str], T]:
    def read(text: str) -> T:
        wanted = text.strip().lower().replace("_", "-")

        for member in kind:
            if _word(member) == wanted:
                return member

        msg = f"expected one of: {_words(kind)}"
        raise ValueError(msg)

    return read


# An empty label and link together remove the button. True when this call adds a button
def _set_buttons(
    presence: Presence, slots: tuple[tuple[str | None, str | None], ...], was: int
) -> bool:
    for slot, (label, url) in enumerate(slots):
        if label is not None or url is not None:
            presence.buttons += [Button() for _ in range(slot + 1 - len(presence.buttons))]
            presence.buttons[slot].label = presence.buttons[slot].label if label is None else label
            presence.buttons[slot].url = presence.buttons[slot].url if url is None else url

    if all(value is None for pair in slots for value in pair):
        return False

    presence.buttons = [button for button in presence.buttons if button.label or button.url]

    # A stored extra button stays, only a call that adds one can break the limit
    return len(presence.buttons) > was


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
    activity_name: str | None = _option(
        "--name", "TEXT", "Activity name, the title of the presence."
    ),
    activity_type: str | None = _option(
        "--type", "TYPE", f"What you are doing: {_words(ActivityType)}."
    ),
    status_display: str | None = _option(
        "--status-display", "WHAT", f"What the member list shows: {_words(StatusDisplay)}."
    ),
    details_url: str | None = _option("--details-url", "URL", "Link of the details line."),
    state_url: str | None = _option("--state-url", "URL", "Link of the state line."),
    large_text: str | None = _option("--large-text", "TEXT", "Hover text of the large image."),
    large_url: str | None = _option("--large-url", "URL", "Link of the large image."),
    small_text: str | None = _option("--small-text", "TEXT", "Hover text of the small image."),
    small_url: str | None = _option("--small-url", "URL", "Link of the small image."),
    party_size: str | None = _option("--party-size", "N", "Current party size."),
    party_max: str | None = _option("--party-max", "N", "Maximum party size."),
    timestamps: str | None = _option(
        "--timestamps", "MODE", f"Time shown: {_words(TimestampMode)}."
    ),
    start: str | None = _option(
        "--start", "TIME", "Custom start, local time as 'YYYY-MM-DD HH:MM:SS'."
    ),
    end: str | None = _option("--end", "TIME", "Custom end, written like --start."),
    button1_label: str | None = _option("--button1-label", "TEXT", "Label of the first button."),
    button1_url: str | None = _option("--button1-url", "URL", "Link of the first button."),
    button2_label: str | None = _option("--button2-label", "TEXT", "Label of the second button."),
    button2_url: str | None = _option("--button2-url", "URL", "Link of the second button."),
) -> None:
    repository = _repository()

    try:
        favourite = repository.get(name)
        store = repository.update
    except FavouriteNotFoundError:
        # Stripped like the window does for a new favourite
        favourite = Favourite(name=name.strip())
        store = repository.add

        if not favourite.name:
            msg = "a favourite needs a name"
            raise ValidationError(msg) from None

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

    filled = sum(1 for button in presence.buttons if button.label or button.url)
    wrong: list[str] = []

    def edit(target: object, field: str, option: str, text: str | None, read: Reader) -> None:
        if text is None:
            return

        try:
            setattr(target, field, read(text))
        except ValueError as e:
            wrong.append(f"{option}: {e}")

    for target, field, option, text in (
        (presence, "client_id", "--client-id", client_id),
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

    edit(presence, "activity_type", "--type", activity_type, _choice(ActivityType))
    edit(presence, "status_display", "--status-display", status_display, _choice(StatusDisplay))
    edit(presence.party, "size", "--party-size", party_size, parse_number)
    edit(presence.party, "maximum", "--party-max", party_max, parse_number)
    edit(presence.timestamps, "mode", "--timestamps", timestamps, _choice(TimestampMode))
    edit(presence.timestamps, "start", "--start", start, parse_time)
    edit(presence.timestamps, "end", "--end", end, parse_time)

    if _set_buttons(presence, slots, filled):
        passed.add("buttons")

    for path, problem in validate_presence(presence).items():
        if path in passed and not (path == "client_id" and not presence.client_id):
            wrong.append(f"{OPTIONS[path]}: {problem}")

    if wrong:
        for message in wrong:
            error(message)

        raise typer.Exit(1)

    store(favourite)
    success(f"Saved {favourite.name!r}")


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
