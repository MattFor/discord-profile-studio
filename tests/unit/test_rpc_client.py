import time

import pytest

from discord_profile_studio.core.exceptions import DiscordUnavailableError, RpcError
from discord_profile_studio.rpc import PresenceClient
from tests.conftest import DiscordIpc

pytestmark = pytest.mark.posix


def test_connect_handshakes_with_the_client_id(discord_ipc: DiscordIpc):
    client = PresenceClient("123")

    client.connect()

    assert client.connected
    assert abs(client.connected_at - time.time()) < 5
    assert discord_ipc.handshakes == ["123"]
    client.close()


def test_update_sends_the_activity(discord_ipc: DiscordIpc):
    client = PresenceClient("123")
    client.connect()

    client.update({"type": 0, "details": "Coding"})

    assert discord_ipc.activities == [{"type": 0, "details": "Coding"}]
    client.close()


def test_an_unknown_client_id_fails_the_connect(discord_ipc: DiscordIpc):
    client = PresenceClient("bad")

    with pytest.raises(RpcError, match="Invalid Client ID"):
        client.connect()

    assert not client.connected
    assert discord_ipc.handshakes == ["bad"]


def test_a_rejected_activity_keeps_the_connection(discord_ipc: DiscordIpc):
    client = PresenceClient("123")
    client.connect()

    with pytest.raises(RpcError, match="rejected the presence: child details fails"):
        client.update({"type": 0, "details": "reject"})

    assert client.connected
    client.update({"type": 0})
    assert discord_ipc.activities == [{"type": 0}]
    client.close()


def test_losing_discord_marks_the_client_disconnected(discord_ipc: DiscordIpc):
    client = PresenceClient("123")
    client.connect()
    discord_ipc.drop()

    with pytest.raises(DiscordUnavailableError):
        client.update({"type": 0})

    assert not client.connected


@pytest.mark.usefixtures("no_discord")
def test_connect_without_discord_says_so():
    client = PresenceClient("123")

    with pytest.raises(DiscordUnavailableError, match="Discord is not running"):
        client.connect()

    assert not client.connected
