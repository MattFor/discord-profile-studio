from contextlib import closing
from typing import TYPE_CHECKING

import typer

from discord_profile_studio import __version__
from discord_profile_studio.cli.console import fail
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.rpc.source import Message, PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository

if TYPE_CHECKING:
    from mcp.server import MCPServer

app = typer.Typer(
    invoke_without_command=True,
    help="Let an AI agent show a presence.\n\nAn MCP server on stdin and stdout.",
)

INSTRUCTIONS = (
    "Shows a Discord Rich Presence on the profile of the user while this server runs. "
    "Everyone who sees the profile can read it: put nothing private in it."
)


def build(source: PresenceSource) -> "MCPServer":
    from mcp.server import MCPServer  # noqa: PLC0415
    from mcp.server.mcpserver.exceptions import ToolError  # noqa: PLC0415

    server = MCPServer("discord-profile-studio", instructions=INSTRUCTIONS, version=__version__)

    @server.tool()
    def list_favourites() -> list[str]:
        """List the saved favourites. Each one is a presence the user designed."""
        try:
            return [favourite.name for favourite in source.repository.all()]
        except StudioError as e:
            raise ToolError(str(e)) from e

    @server.tool()
    def show_presence(
        favourite: str, details: str | None = None, state: str | None = None
    ) -> Message:
        """Show a favourite as the user's presence until clear_presence or the end of the session.

        details and state replace its first and second line, 2 to 128 characters each.
        """
        lines = {"details": details, "state": state}

        try:
            return source.show(favourite, {k: v for k, v in lines.items() if v is not None})
        except StudioError as e:
            raise ToolError(str(e)) from e

    @server.tool()
    def clear_presence() -> None:
        """Remove the presence that show_presence set."""
        source.clear()

    return server


@app.callback()
def serve() -> None:
    with closing(PresenceSource(FavouriteRepository(favourites_file()))) as source:
        try:
            server = build(source)
        except ImportError:  # Version 1 has no MCPServer
            fail("dps mcp needs the Python package mcp 2 or newer: pip install 'mcp>=2.0'")

        server.run()
