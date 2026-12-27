from typing import Any

import pytest

from discord_profile_studio.core.exceptions import (
    DiscordBusyError,
    DiscordUnavailableError,
    RpcError,
)
from discord_profile_studio.models import Presence
from discord_profile_studio.rpc import PresenceClient, PresenceSession


class FakeClient(PresenceClient):
    def __init__(self) -> None:
        super().__init__("")
        self.handshakes: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.failure: RpcError | None = None
        self.reachable = True
        self.busy = False

    def connect(self) -> None:
        if not self.reachable:
            msg = "Discord is not running"
            raise DiscordUnavailableError(msg)

        if self.busy:
            msg = "Discord has not answered yet"
            raise DiscordBusyError(msg)

        self.handshakes.append(self.client_id)
        self.connected = True

    def update(self, activity: dict[str, Any]) -> None:
        if self.failure is not None:
            raise self.failure

        self.sent.append(activity)

    def close(self) -> None:
        self.connected = False


@pytest.fixture
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def session(client: FakeClient) -> PresenceSession:
    return PresenceSession(client)


def test_apply_connects_with_the_presence_client_id(client: FakeClient, session: PresenceSession):
    session.apply(Presence(client_id="1", details="Coding"))

    assert client.handshakes == ["1"]
    assert client.sent == [{"type": 0, "details": "Coding"}]


def test_a_new_client_id_reconnects(client: FakeClient, session: PresenceSession):
    session.apply(Presence(client_id="1"))
    session.apply(Presence(client_id="2"))
    session.apply(Presence(client_id="2", state="Again"))

    assert client.handshakes == ["1", "2"]


def test_a_rejected_presence_keeps_the_previous_one(client: FakeClient, session: PresenceSession):
    shown = Presence(client_id="1", details="Coding")
    session.apply(shown)
    client.failure = RpcError("rejected")

    with pytest.raises(RpcError):
        session.apply(Presence(client_id="1", details="x"))

    assert session.current is shown


def test_a_refused_client_id_puts_the_previous_presence_back_at_once(
    client: FakeClient, session: PresenceSession, monkeypatch: pytest.MonkeyPatch
):
    connect = client.connect

    def refuse_two() -> None:
        connect()

        if client.client_id == "2":
            client.close()
            msg = "Invalid Client ID"
            raise RpcError(msg)

    session.apply(Presence(client_id="1", details="Coding"))
    monkeypatch.setattr(client, "connect", refuse_two)

    with pytest.raises(RpcError, match="Invalid Client ID"):
        session.apply(Presence(client_id="2"))

    assert client.handshakes == ["1", "2", "1"]
    assert client.sent == [{"type": 0, "details": "Coding"}] * 2


def test_without_discord_the_presence_waits_for_a_refresh(
    client: FakeClient,
    session: PresenceSession,
):
    client.reachable = False
    waiting = Presence(client_id="1", details="Coding")

    with pytest.raises(DiscordUnavailableError):
        session.apply(waiting)

    assert session.current is waiting
    client.reachable = True
    session.refresh()
    assert client.sent == [{"type": 0, "details": "Coding"}]


def test_refresh_reconnects_after_discord_restarts(client: FakeClient, session: PresenceSession):
    session.apply(Presence(client_id="1"))
    client.close()

    session.refresh()

    assert client.handshakes == ["1", "1"]
    assert len(client.sent) == 2


def test_refresh_before_any_apply_does_nothing(client: FakeClient, session: PresenceSession):
    session.refresh()

    assert (client.handshakes, client.sent) == ([], [])


def test_stop_drops_the_presence(client: FakeClient, session: PresenceSession):
    session.apply(Presence(client_id="1"))

    session.stop()

    assert session.current is None
    assert not client.connected
