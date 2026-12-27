from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from discord_profile_studio import __version__
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.store import TokenStore, open_store
from discord_profile_studio.cli.console import fail
from discord_profile_studio.core.exceptions import (
    AuthError,
    FavouriteNotFoundError,
    StudioError,
    ValidationError,
)
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.core.validation import validate_presence, validate_profile
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.models.profile import PICTURES
from discord_profile_studio.rpc.source import Message, PresenceSource
from discord_profile_studio.storage import pictures
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import (
    favourite_to_dict,
    presence_from_dict,
    profile_from_dict,
)
from discord_profile_studio.system.discord_app import PROFILE_PLACE, open_profile_settings
from discord_profile_studio.widgets.api import WidgetApi, check_ready, push_all, token_account
from discord_profile_studio.widgets.spec import layout, problems

if TYPE_CHECKING:
    from mcp.server import MCPServer

app = typer.Typer(
    invoke_without_command=True,
    help="Let an AI agent edit favourites and show them.\n\nAn MCP server on stdin and stdout.",
)

INSTRUCTIONS = (
    "Edits the saved Discord looks of the user, called favourites, and puts them on Discord. "
    "A favourite holds a Rich Presence, profile widgets, and the texts, pictures and colours of a "
    "profile. show_presence shows the presence while this server runs, push_widgets sends the "
    "widgets. Discord lets no program change the profile part: show_profile_settings opens the "
    "page, and the user pastes the values from get_favourite. Everyone who sees the profile can "
    "read all of it: put nothing private in it."
)


# A new or a saved favourite, with whole fields of its presence and its profile replaced
def _edited(
    stored: Favourite, presence: Message, profile: Message, tags: list[str] | None
) -> Favourite:
    shown = presence_from_dict(presence)
    look = profile_from_dict(profile)

    # Given as a file, kept as a copy. The name of a copy is what get_favourite answers with
    for key in PICTURES:
        if (value := getattr(look, key)) and pictures.find(value) is None:
            setattr(look, key, pictures.keep(Path(value).expanduser()))

    edited = replace(
        stored,
        presence=replace(stored.presence, **{key: getattr(shown, key) for key in presence}),
        profile=replace(stored.profile, **{key: getattr(look, key) for key in profile}),
        tags=stored.tags if tags is None else tags,
    )
    wrong = [
        f"{part}.{path}: {problem}"
        for part, given, found in (
            ("presence", presence, validate_presence(edited.presence)),
            ("profile", profile, validate_profile(edited.profile)),
        )
        for path, problem in found.items()
        if path.partition(".")[0] in given
    ]

    if wrong:
        raise ValidationError("; ".join(wrong))

    return edited


# stdin carries the protocol, so nobody can type a passphrase here
def _tokens() -> TokenStore:
    store = open_store()

    if isinstance(store, EncryptedFileStore) and store.locked:
        msg = "the token store needs its passphrase: the user runs dps widget push, or the window"
        raise AuthError(msg)

    return store


def _set_values(stored: Favourite, application_id: str, values: dict[str, str]) -> None:
    widget = next((w for w in stored.widgets if w.application_id == application_id), None)

    if widget is None:
        ids = ", ".join(widget.application_id for widget in stored.widgets) or "none"
        msg = f"no widget of application {application_id}, the favourite has: {ids}"
        raise ValidationError(msg)

    fields = {field.name: field for field in widget.fields}

    if unknown := values.keys() - fields.keys():
        msg = f"no field {', '.join(sorted(unknown))}, the widget has: {', '.join(fields)}"
        raise ValidationError(msg)

    changed = [replace(fields[name], value=value) for name, value in values.items()]

    if wrong := problems(changed, layout(changed)):
        raise ValidationError("; ".join(wrong))

    for field in changed:
        fields[field.name].value = field.value


# Each public method is a tool, its docstring is what the agent reads
class Tools:
    def __init__(self, source: PresenceSource) -> None:
        self.source: PresenceSource = source
        self.repository: FavouriteRepository = source.repository

    def list_favourites(self) -> list[str]:
        """List the names of the saved favourites."""
        return [favourite.name for favourite in self.repository.all()]

    def get_favourite(self, name: str) -> dict[str, Any]:
        """Read a favourite: its presence, widgets, profile and tags."""
        return favourite_to_dict(self.repository.get(name))

    def save_favourite(
        self,
        name: str,
        presence: dict[str, Any] | None = None,
        profile: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change a favourite, or make a new one, and return all of it.

        Fields that are left out keep their value. An empty text removes one.

        presence: client_id (application ID, needed to show it), name, details and state (2 to 128
        characters), details_url, state_url, activity_type (0 playing, 2 listening, 3 watching,
        5 competing), status_display (0 name, 1 state, 2 details), large_image and small_image
        ({"key": image name or https link, "text": on hover, "url": link}), party
        ({"size": 2, "maximum": 4}), timestamps ({"mode": "none", "since_start", "since_connect",
        "since_update", "local_time" or "custom", "start": and "end": Unix seconds for custom}),
        buttons (at most two, [{"label": up to 32 characters, "url": link}]).

        profile: display_name (32), pronouns (40), about (190), status (128), avatar and banner
        (path of a PNG, JPEG, GIF or WebP file), banner_color, primary_color and accent_color
        (#RRGGBB), extras (decoration, effect and nameplate, as a reminder).
        """
        new = False

        try:
            stored = self.repository.get(name)
        except FavouriteNotFoundError:
            new = True
            stored = Favourite(name=name.strip())

            if not stored.name:
                msg = "a favourite needs a name"
                raise ValidationError(msg) from None

        edited = _edited(stored, presence or {}, profile or {}, tags)

        if new:
            self.repository.add(edited)
        else:
            edited = self.repository.update(edited)

        return favourite_to_dict(edited)

    def rename_favourite(self, name: str, new_name: str) -> None:
        """Rename a favourite."""
        if not new_name.strip():
            msg = "a favourite needs a name"
            raise ValidationError(msg)

        self.repository.rename(name, new_name.strip())

    def delete_favourite(self, name: str) -> None:
        """Delete a favourite for good. Only when the user asked for it."""
        self.repository.delete(name)

    def show_presence(
        self, favourite: str, details: str | None = None, state: str | None = None
    ) -> dict[str, Any]:
        """Show a favourite as the user's presence until clear_presence or the end of the session.

        Several favourites show beside each other. Discord shows only one that is Playing, so a
        second one takes the place of the first: "replaced" has its name.

        details and state replace its first and second line, 2 to 128 characters each.
        """
        lines = {"details": details, "state": state}

        changes = {k: v for k, v in lines.items() if v is not None}
        return self.source.show(favourite, changes, favourite)

    def clear_presence(self, favourite: str | None = None) -> None:
        """Remove a favourite that show_presence set, or all of them when it is left out."""
        self.source.clear(favourite)

    def set_widget_values(
        self, favourite: str, application_id: str, values: dict[str, str]
    ) -> None:
        """Fill in fields of a widget of a favourite: field name to value, as get_favourite shows.

        Values are texts, also for numbers. A duration is written like "6h 30m", an image as a link.
        """
        stored = self.repository.get(favourite)
        _set_values(stored, application_id, values)
        self.repository.update(stored)

    def push_widgets(self, favourite: str) -> int:
        """Send the widgets of a favourite to the user's profile. Returns how many."""
        widgets = self.repository.get(favourite).widgets
        check_ready((widget, layout(widget.fields)) for widget in widgets)
        store = _tokens()
        push_all(widgets, lambda app_id: WidgetApi(store.get(token_account(app_id))))
        return len(widgets)

    def show_profile_settings(self) -> str:
        """Open the page of the Discord app where the user pastes the values of a profile."""
        if open_profile_settings():
            return "Discord shows its profile settings"

        return f"No Discord app opens links here. The user opens Discord: {PROFILE_PLACE}"


def build(source: PresenceSource) -> "MCPServer":
    from mcp.server import MCPServer  # noqa: PLC0415
    from mcp.server.mcpserver.exceptions import ToolError  # noqa: PLC0415

    def told[**P, R](tool: Callable[P, R]) -> Callable[P, R]:
        @wraps(tool)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return tool(*args, **kwargs)
            except StudioError as e:
                raise ToolError(str(e)) from e

        return run

    server = MCPServer("discord-profile-studio", instructions=INSTRUCTIONS, version=__version__)
    tools = Tools(source)

    for name in vars(Tools):
        if not name.startswith("_"):
            server.add_tool(told(getattr(tools, name)))

    return server


@app.callback()
def serve() -> None:
    with closing(PresenceSource(FavouriteRepository(favourites_file()))) as source:
        try:
            server = build(source)
        except ImportError:  # Version 1 has no MCPServer
            fail("dps mcp needs the Python package mcp 2 or newer: pip install 'mcp>=2.0'")

        server.run()
