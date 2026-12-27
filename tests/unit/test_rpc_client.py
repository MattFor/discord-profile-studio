import json
import socket
import struct
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from discord_profile_studio.core.exceptions import (
    DiscordBusyError,
    DiscordUnavailableError,
    RpcError,
)
from discord_profile_studio.rpc import PresenceClient, ipc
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


# Answers the handshake with these pieces, then hangs up
def answer_once(server: socket.socket, pieces: list[bytes]) -> None:
    connection, _ = server.accept()

    with connection:
        connection.recv(4096)

        for piece in pieces:
            connection.sendall(piece)
            time.sleep(0.02)


@pytest.fixture
def raw_discord(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    path = str(sock_dir / "discord-ipc-0")
    monkeypatch.setattr(ipc, "candidate_sockets", lambda: [path])

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(path)
        server.listen()
        yield server


READY = json.dumps({"evt": "READY"}).encode()
HEADER = struct.pack("<II", 1, len(READY))


def test_an_answer_that_arrives_in_pieces_is_put_together(raw_discord: socket.socket):
    pieces = [HEADER[:3], HEADER[3:], READY[:5], READY[5:]]
    threading.Thread(target=answer_once, args=(raw_discord, pieces), daemon=True).start()
    client = PresenceClient("123")

    client.connect()

    assert client.connected
    client.close()


@pytest.mark.parametrize("pieces", [[], [HEADER[:3]], [HEADER, READY[:5]], [HEADER, b"x" * 100]])
def test_a_broken_answer_is_a_lost_connection(raw_discord: socket.socket, pieces: list[bytes]):
    threading.Thread(target=answer_once, args=(raw_discord, pieces), daemon=True).start()
    client = PresenceClient("123")

    with pytest.raises(DiscordUnavailableError, match="Lost the connection to Discord"):
        client.connect()

    assert not client.connected


def test_a_connection_that_discord_lets_wait_stays_in_line(
    raw_discord: socket.socket, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("discord_profile_studio.rpc.client.PROMPT", 0.05)
    raw_discord.settimeout(0.2)
    client = PresenceClient("123")

    for _ in range(3):
        with pytest.raises(DiscordBusyError, match="about twice a minute"):
            client.connect()

    connection, _ = raw_discord.accept()

    with connection:
        with pytest.raises(TimeoutError):
            raw_discord.accept()

        connection.sendall(HEADER + READY)
        client.connect()
        assert client.connected
        client.close()


def test_a_waiting_connection_that_ends_is_made_again(
    raw_discord: socket.socket, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("discord_profile_studio.rpc.client.PROMPT", 0.05)
    client = PresenceClient("123")

    with pytest.raises(DiscordBusyError):
        client.connect()

    raw_discord.accept()[0].close()

    with pytest.raises(DiscordUnavailableError, match="Lost the connection"):
        client.connect()

    threading.Thread(target=answer_once, args=(raw_discord, [HEADER, READY]), daemon=True).start()
    client.connect()
    assert client.connected
    client.close()


def test_update_before_connect_says_so():
    with pytest.raises(DiscordUnavailableError, match="Not connected to Discord"):
        PresenceClient("123").update({"type": 0})


@pytest.mark.usefixtures("no_discord")
def test_connect_without_discord_says_so():
    client = PresenceClient("123")

    with pytest.raises(DiscordUnavailableError, match="Discord is not running"):
        client.connect()

    assert not client.connected
