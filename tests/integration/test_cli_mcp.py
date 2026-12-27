import asyncio
import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from typer.testing import CliRunner

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import mcp as mcp_cli
from discord_profile_studio.models import Favourite, FieldType, Profile, Widget, WidgetField
from discord_profile_studio.rpc import Presences, PresenceSession
from discord_profile_studio.rpc.source import PresenceSource
from discord_profile_studio.storage import pictures
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.widgets.api import token_account
from tests.conftest import WIDGET_APP, WIDGET_TOKEN, FakeDiscord, MemoryStore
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
    source = PresenceSource(repository, Presences(lambda: PresenceSession(client)))
    yield source
    source.close()


def call(source: PresenceSource, tool: str, **arguments: object) -> Any:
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


def test_every_tool_explains_itself(source: PresenceSource):
    async def run() -> Any:
        async with mcp.Client(mcp_cli.build(source)) as session:
            return await session.list_tools()

    tools = {tool.name: tool for tool in asyncio.run(run()).tools}

    assert tools.keys() == {name for name in vars(mcp_cli.Tools) if not name.startswith("_")}
    assert all(tool.description for tool in tools.values())
    assert set(tools["save_favourite"].input_schema["properties"]) == {
        *("name", "presence", "profile", "tags"),
    }


def test_an_agent_makes_a_favourite_and_changes_parts_of_it(source: PresenceSource, picture: Path):
    made = call(
        source,
        "save_favourite",
        name="Night Owl",
        presence={"client_id": "123456789012345678", "details": "Night shift", "state": "Track 3"},
        profile={"display_name": "Owl", "avatar": str(picture)},
        tags=["music"],
    )
    assert not made.is_error, made.content
    kept = pictures.keep(picture)
    assert made.structured_content["profile"] == {"display_name": "Owl", "avatar": kept}

    # What get_favourite answers with can be sent back
    profile = call(source, "get_favourite", name="Night Owl").structured_content["profile"]
    changed = call(
        source,
        "save_favourite",
        name="Night Owl",
        presence={"state": ""},
        profile=profile | {"pronouns": "they/them"},
    )
    assert not changed.is_error, changed.content

    stored = source.repository.get("Night Owl")
    assert (stored.presence.details, stored.presence.state) == ("Night shift", "")
    assert stored.profile == Profile("Owl", "they/them", avatar=kept)
    assert stored.tags == ["music"]


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        ({"presence": {"details": "x"}}, "presence.details: use at least 2 characters"),
        ({"profile": {"accent_color": "teal"}}, "profile.accent_color: write a colour"),
        ({"profile": {"avatar": "/missing.png"}}, "missing.png is not a PNG"),
        ({"presence": {"colour": "red"}}, "presence.colour: unknown key"),
    ],
)
def test_an_agent_reads_what_to_fix_and_nothing_is_saved(
    source: PresenceSource, arguments: dict[str, object], problem: str
):
    before = source.repository.all()

    for name in ("Coding", "New"):
        result = call(source, "save_favourite", name=name, **arguments)
        assert result.is_error
        assert problem in result.content[0].text

    assert source.repository.all() == before


def test_an_agent_renames_and_deletes(source: PresenceSource):
    assert not call(source, "rename_favourite", name="Coding", new_name=" Work ").is_error
    assert call(source, "rename_favourite", name="Work", new_name=" ").is_error
    assert call(source, "save_favourite", name=" ").is_error
    assert [favourite.name for favourite in source.repository.all()] == ["Work"]

    assert not call(source, "delete_favourite", name="Work").is_error
    assert source.repository.all() == []
    assert "Work" in call(source, "get_favourite", name="Work").content[0].text


def test_an_agent_fills_in_and_pushes_a_widget(
    source: PresenceSource, discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
):
    stored = source.repository.get("Coding")
    fields = [
        WidgetField("rank"),
        WidgetField("level", FieldType.NUMBER),
        WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png"),
    ]
    stored.widgets = [Widget(WIDGET_APP, "Stats", fields)]
    source.repository.update(stored)
    tokens = MemoryStore()
    tokens.set(token_account(WIDGET_APP), WIDGET_TOKEN)
    monkeypatch.setattr(mcp_cli, "open_store", lambda: tokens)
    widget = {"favourite": "Coding", "application_id": WIDGET_APP}

    wrong = call(source, "set_widget_values", **widget, values={"level": "high"})
    assert "level" in wrong.content[0].text
    unknown = call(source, "set_widget_values", **widget, values={"score": "7"})
    assert "no field score, the widget has: rank, level, cover" in unknown.content[0].text
    other = call(source, "set_widget_values", **widget | {"application_id": "1"}, values={})
    assert f"the favourite has: {WIDGET_APP}" in other.content[0].text

    values = {"rank": "Gold", "level": "7"}
    assert not call(source, "set_widget_values", **widget, values=values).is_error
    assert call(source, "push_widgets", favourite="Coding").structured_content == {"result": 1}
    (sent,) = [payload for method, _, _, payload in discord.calls if method == "PATCH"]
    assert "Gold" in json.dumps(sent)


def test_an_agent_is_told_that_the_token_store_is_locked(
    source: PresenceSource, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(mcp_cli, "open_store", lambda: EncryptedFileStore(tmp_path / "tokens.enc"))

    result = call(source, "push_widgets", favourite="Coding")

    assert result.is_error
    assert "needs its passphrase" in result.content[0].text


@pytest.mark.parametrize(("opens", "said"), [(True, "Discord shows"), (False, "User Settings")])
def test_an_agent_opens_the_profile_settings(
    source: PresenceSource, monkeypatch: pytest.MonkeyPatch, *, opens: bool, said: str
):
    monkeypatch.setattr(mcp_cli, "open_profile_settings", lambda: opens)

    assert said in call(source, "show_profile_settings").content[0].text


def test_an_agent_reads_why_the_favourites_cannot_be_listed(source: PresenceSource, store: Path):
    store.write_text("{broken", encoding="utf-8")

    result = call(source, "list_favourites")

    assert result.is_error
    assert "not valid JSON" in result.content[0].text


def test_a_real_process_speaks_mcp_on_stdin_and_stdout():
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }

    result = subprocess.run(
        [sys.executable, "-m", "discord_profile_studio", "mcp"],
        input=json.dumps(hello) + "\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )

    (answer,) = map(json.loads, result.stdout.splitlines())
    assert answer["result"]["serverInfo"]["name"] == "discord-profile-studio"


@pytest.mark.parametrize("found", [None, ModuleType("mcp.server")], ids=["none", "version-1"])
def test_mcp_names_the_version_it_needs(monkeypatch: pytest.MonkeyPatch, found: ModuleType | None):
    monkeypatch.setitem(sys.modules, "mcp.server", found)

    result = CliRunner().invoke(app, ["mcp"])

    assert result.exit_code == 1
    assert "mcp>=2.0" in result.output
