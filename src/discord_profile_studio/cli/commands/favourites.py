from pathlib import Path

import typer
from rich.markup import escape

from discord_profile_studio.cli.console import (
    confirm,
    console,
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
from discord_profile_studio.core.exceptions import (
    FavouriteNotFoundError,
    StorageError,
    ValidationError,
)
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.gui.controller import StudioController, matches
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.storage.document import free_name, from_text, to_text
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import favourite_to_dict

app = typer.Typer(
    no_args_is_help=True,
    help="Save, list and change favourites. A favourite is a named presence with its widgets.",
)

SOURCES = ("customrp", "dps")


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

    if client_id is not None:
        presence.client_id = client_id

    if details is not None:
        presence.details = details

    if state is not None:
        presence.state = state

    if large_image is not None:
        presence.large_image.key = large_image

    if small_image is not None:
        presence.small_image.key = small_image

    if tag:
        favourite.tags = list(dict.fromkeys(text.strip() for text in tag if text.strip()))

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
