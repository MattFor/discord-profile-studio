import asyncio
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from typer.testing import CliRunner

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import mcp as mcp_cli
from discord_profile_studio.models import Favourite
from discord_profile_studio.rpc import PresenceSession
from discord_profile_studio.rpc.source import PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.unit.test_presence_session import FakeClient

mcp = pytest.importorskip("mcp")


@pytest.fixture
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def source(store: Path, favourite: Favourite, client: FakeClient) -> Iterator[PresenceSource]:
    favourite.presence.client_id = "123456789012345678"
    repository = FavouriteRepository(store)
    repository.add(favourite)
    source = PresenceSource(repository, PresenceSession(client))
    yield source
    source.close()


def call(source: PresenceSource, tool: str, **arguments: str) -> Any:
    async def run() -> Any:
        async with mcp.Client(mcp_cli.build(source)) as session:
            return await session.call_tool(tool, arguments)

    return asyncio.run(run())


def test_an_agent_shows_and_clears_a_favourite(source: PresenceSource, client: FakeClient):
    assert call(source, "list_favourites").structured_content == {"result": ["Coding"]}

    shown = call(source, "show_presence", favourite="Coding", details="Reviewing")
    assert not shown.is_error
    assert client.sent[-1]["details"] == "Reviewing"

    call(source, "clear_presence")
    assert not client.connected


def test_an_agent_reads_why_a_presence_was_refused(source: PresenceSource, client: FakeClient):
    result = call(source, "show_presence", favourite="Coding", details="x" * 200)

    assert result.is_error
    assert "details: use at most 128 characters" in result.content[0].text
    assert client.sent == []


@pytest.mark.parametrize("found", [None, ModuleType("mcp.server")], ids=["none", "version-1"])
def test_mcp_names_the_version_it_needs(monkeypatch: pytest.MonkeyPatch, found: ModuleType | None):
    monkeypatch.setitem(sys.modules, "mcp.server", found)

    result = CliRunner().invoke(app, ["mcp"])

    assert result.exit_code == 1
    assert "mcp>=2.0" in result.output
