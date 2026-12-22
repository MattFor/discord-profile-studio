import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from discord_profile_studio.core.exceptions import RpcError
from discord_profile_studio.models import Favourite
from discord_profile_studio.rpc import PresenceSession
from discord_profile_studio.rpc.source import PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.unit.test_presence_session import FakeClient

CLIENT_ID = "123456789012345678"


@pytest.fixture
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def source(store: Path, favourite: Favourite, client: FakeClient) -> Iterator[PresenceSource]:
    favourite.presence.client_id = CLIENT_ID
    repository = FavouriteRepository(store)
    repository.add(favourite)
    source = PresenceSource(repository, PresenceSession(client, interval=0.02))
    yield source
    source.close()


def test_a_favourite_gives_the_look_and_the_program_replaces_whole_fields(
    source: PresenceSource, client: FakeClient
):
    changes = {"details": "A song", "large_image": {"key": "cover"}}

    reply = source.answer({"cmd": "show", "favourite": "Coding", "presence": changes})

    assert reply == {"shown": True}
    assert client.handshakes == [CLIENT_ID]
    assert client.sent[0]["name"] == "Studio"
    assert client.sent[0]["details"] == "A song"
    assert client.sent[0]["assets"] == {"large_image": "cover"}


def test_only_what_the_program_sends_is_checked(source: PresenceSource, client: FakeClient):
    stored = source.repository.get("Coding")
    stored.presence.state = "x"
    source.repository.update(stored)
    request = {"cmd": "show", "favourite": "Coding", "presence": {"details": "A song"}}

    assert source.answer(request) == {"shown": True}
    assert client.sent[0]["state"] == "x"
    assert (
        "large_image.url"
        in source.answer({**request, "presence": {"large_image": {"url": "nowhere"}}})["error"]
    )


def test_a_presence_needs_no_favourite(source: PresenceSource, client: FakeClient):
    presence = {"client_id": CLIENT_ID, "details": "Alone"}

    assert source.answer({"cmd": "show", "presence": presence}) == {"shown": True}
    assert client.sent[0] == {"type": 0, "details": "Alone"}


def test_the_same_presence_again_keeps_its_start(source: PresenceSource):
    request = {"cmd": "show", "favourite": "Coding"}
    source.answer(request)
    source.session.updated = 1

    assert source.answer(request) == {"shown": True}
    assert source.session.updated == 1


def test_a_presence_waits_for_discord(source: PresenceSource, client: FakeClient):
    client.reachable = False
    reply = source.answer({"cmd": "show", "favourite": "Coding"})
    assert reply == {
        "shown": False,
        "warning": "Discord is not running; it shows once Discord is running",
    }

    client.reachable = True
    deadline = time.monotonic() + 5

    while not client.sent and time.monotonic() < deadline:
        time.sleep(0.01)

    assert client.sent[0]["details"] == "Writing tests"


def test_clear_disconnects_and_a_later_show_connects_again(
    source: PresenceSource, client: FakeClient
):
    source.answer({"cmd": "show", "favourite": "Coding"})

    assert source.answer({"cmd": "clear"}) == {"shown": False}
    assert not client.connected
    assert source.answer({"cmd": "show", "favourite": "Coding"}) == {"shown": True}
    assert client.handshakes == [CLIENT_ID, CLIENT_ID]


def test_a_refused_presence_is_reported(source: PresenceSource, client: FakeClient):
    client.failure = RpcError("Discord rejected the presence")

    assert source.answer({"cmd": "show", "favourite": "Coding"}) == {
        "error": "Discord rejected the presence"
    }


def test_favourites_are_listed_by_name(source: PresenceSource):
    assert source.answer({"cmd": "favourites"}) == {"favourites": ["Coding"]}


@pytest.mark.parametrize(
    ("request_", "problem"),
    [
        pytest.param([], "expected a JSON object", id="no-object"),
        pytest.param({"cmd": "dance"}, "unknown command 'dance'", id="command"),
        pytest.param({"cmd": "show", "favourite": 1}, "favourite must be a string", id="name"),
        pytest.param({"cmd": "show", "presence": []}, "presence an object", id="presence"),
        pytest.param({"cmd": "show", "favourite": "Gone"}, "no favourite named", id="missing"),
        pytest.param({"cmd": "show"}, "client_id: enter the client ID", id="client-id"),
        pytest.param(
            {"cmd": "show", "favourite": "Coding", "presence": {"colour": "red"}},
            "presence.colour: unknown key",
            id="unknown-key",
        ),
        pytest.param(
            {"cmd": "show", "favourite": "Coding", "presence": {"details_url": "javascript:x"}},
            "details_url: expected a link",
            id="link",
        ),
    ],
)
def test_a_bad_request_shows_nothing(
    source: PresenceSource, client: FakeClient, request_: object, problem: str
):
    assert problem in source.answer(request_)["error"]
    assert client.sent == []
