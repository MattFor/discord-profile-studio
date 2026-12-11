from typing import Any, override

import typer
from typer.core import TyperCommand

from discord_profile_studio.auth.store import AUTO, BACKENDS, canonical
from discord_profile_studio.core.exceptions import AuthError
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.storage.repository import FavouriteRepository


# NAME in the usage line like a man page; Typer writes {NAME}, which reads as a set of choices
class Command(TyperCommand):
    @override
    def collect_usage_pieces(self, ctx: Any) -> list[str]:
        pieces = super().collect_usage_pieces(ctx)
        return [piece.removeprefix("{").removesuffix("}") for piece in pieces]


# Completion runs on every Tab press: a missing or broken file completes nothing, silently
def _saved() -> list[Favourite]:
    try:
        return FavouriteRepository(favourites_file()).all()
    except Exception:
        return []


def complete_favourite(incomplete: str) -> list[str]:
    return [favourite.name for favourite in _saved() if favourite.name.startswith(incomplete)]


# The widgets of the favourite typed before, or of every favourite when there is none
def complete_application(ctx: typer.Context, incomplete: str) -> list[tuple[str, str]]:
    saved = _saved()
    chosen = [favourite for favourite in saved if favourite.name == ctx.params.get("favourite")]
    found: dict[str, str] = {}

    for favourite in chosen or saved:
        for widget in favourite.widgets:
            found.setdefault(widget.application_id, widget.name)

    return [(key, name) for key, name in found.items() if key.startswith(incomplete)]


def complete_field(ctx: typer.Context, incomplete: str) -> list[str]:
    return [
        field.name
        for favourite in _saved()
        if favourite.name == ctx.params.get("favourite")
        for widget in favourite.widgets
        if widget.application_id == ctx.params.get("application_id")
        for field in widget.fields
        if field.name.startswith(incomplete)
    ]


def complete_backend(incomplete: str) -> list[str]:
    return [name for name in (AUTO, *BACKENDS) if name.startswith(incomplete)]


def checked_backend(value: str | None) -> str | None:
    if value is None:
        return None

    try:
        return canonical(value)
    except AuthError as e:
        raise typer.BadParameter(str(e)) from e


# Digits only: the ID goes into Discord API paths, and every application ID is a snowflake
def checked_application(value: str) -> str:
    if not (value.isascii() and value.isdigit()):
        msg = f"{value!r} is not an application ID, expected the number from the Developer Portal"
        raise typer.BadParameter(msg)

    return value


NAME = typer.Argument(
    ...,
    metavar="NAME",
    help="Name of a saved favourite.",
    autocompletion=complete_favourite,
    show_default=False,
)
FAVOURITE = typer.Argument(
    ...,
    metavar="FAVOURITE",
    help="Name of the saved favourite that holds the widgets.",
    autocompletion=complete_favourite,
    show_default=False,
)
APPLICATION_ID = typer.Argument(
    ...,
    metavar="APP_ID",
    help="Application ID of the widget, the number from the Developer Portal.",
    callback=checked_application,
    autocompletion=complete_application,
    show_default=False,
)
CLIENT_ID = typer.Option(
    None,
    "--client-id",
    "-c",
    metavar="ID",
    help="Application ID that shows the presence, the number from the Developer Portal.",
)
DETAILS = typer.Option(
    None,
    "--details",
    "-d",
    metavar="TEXT",
    help="First line under the activity name.",
)
STATE = typer.Option(
    None,
    "--state",
    "-s",
    metavar="TEXT",
    help="Second line under the activity name.",
)
LARGE_IMAGE = typer.Option(
    None,
    "--large-image",
    metavar="KEY",
    help="Large image: an art asset key of the application, or an image URL.",
)
SMALL_IMAGE = typer.Option(
    None,
    "--small-image",
    metavar="KEY",
    help="Small image in the corner of the large one: an asset key or an image URL.",
)
JSON_OUTPUT = typer.Option(False, "--json", help="Print JSON for scripts instead of a table.")
BACKEND = typer.Option(
    None,
    "--backend",
    "-b",
    metavar="NAME",
    help="Token store for this run: keyring, encrypted-file or auto. "
    "Default: the one chosen with dps auth store.",
    callback=checked_backend,
    autocompletion=complete_backend,
)
