import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

if sys.platform != "linux":
    pytest.skip("only Linux has MPRIS", allow_module_level=True)

from jeepney import HeaderFields, MessageType, message_bus, new_error, new_method_return
from jeepney.io.blocking import Proxy, open_dbus_connection

from discord_profile_studio.core.exceptions import PlayerError
from discord_profile_studio.players import Track, linux
from discord_profile_studio.players.linux import LinuxPlayers

DAEMON = shutil.which("dbus-daemon")
METADATA = {
    "xesam:title": ("s", "Song"),
    "xesam:artist": ("as", ["Band", "Guest"]),
    "xesam:album": ("s", "Album"),
    "mpris:artUrl": ("s", "https://a.example/c.jpg"),
    "mpris:length": ("x", 200_000_000),
}

pytestmark = pytest.mark.skipif(DAEMON is None, reason="requires dbus-daemon")


# A player that serves MPRIS on a bus, from its own thread and connection
class FakePlayer:
    def __init__(self, address: str, name: str, **changes: Any) -> None:
        self.position: int = 30_000_000
        self.hangs: bool = False
        self.root: dict[str, Any] = {"Identity": ("s", name.title())}
        self.player: dict[str, Any] = {
            "PlaybackStatus": ("s", "Playing"),
            "Metadata": ("a{sv}", METADATA),
            **changes,
        }
        self.connection: Any = open_dbus_connection(bus=address)
        Proxy(message_bus, self.connection).RequestName(f"org.mpris.MediaPlayer2.{name}")
        self.stopped: threading.Event = threading.Event()
        self.thread: threading.Thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while not self.stopped.is_set():
            try:
                message = self.connection.receive(timeout=0.02)
            except TimeoutError:
                continue
            except ConnectionResetError:
                return

            if message.header.message_type is MessageType.method_call and not self.hangs:
                self.connection.send(self._answer(message))

    def _answer(self, message: Any) -> Any:
        interface, *names = message.body
        root = interface == "org.mpris.MediaPlayer2"
        properties = self.root if root else self.player

        if message.header.fields[HeaderFields.member] == "GetAll":
            return new_method_return(message, "a{sv}", (properties,))

        found = properties.get(names[0])

        if names[0] == "Position":
            found = ("x", self.position)

        if found is None:
            return new_error(message, "org.freedesktop.DBus.Error.UnknownProperty")

        return new_method_return(message, "v", (found,))

    def close(self) -> None:
        self.stopped.set()
        self.thread.join(5)
        self.connection.close()


type Open = Callable[..., FakePlayer]


@pytest.fixture
def daemon(tmp_path: Path) -> Iterator[subprocess.Popen[str]]:
    process = subprocess.Popen(  # noqa: S603
        [
            str(DAEMON),
            "--session",
            "--nofork",
            "--print-address=1",
            f"--address=unix:dir={tmp_path}",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    yield process
    process.kill()
    process.communicate()


@pytest.fixture
def bus(daemon: subprocess.Popen[str], monkeypatch: pytest.MonkeyPatch) -> str:
    assert daemon.stdout is not None
    address = daemon.stdout.readline().strip()
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    return address


@pytest.fixture
def open_player(bus: str) -> Iterator[Open]:
    opened: list[FakePlayer] = []

    def start(name: str, **changes: Any) -> FakePlayer:
        opened.append(FakePlayer(bus, name, **changes))
        return opened[-1]

    yield start

    for player in opened:
        player.close()


@pytest.fixture
def players(bus: str) -> Iterator[LinuxPlayers]:
    assert bus
    players = LinuxPlayers()
    yield players
    players.close()


def test_a_player_tells_its_track(open_player: Open, players: LinuxPlayers):
    assert players.playing() is None
    open_player("vlc", Rate=("d", 1.5))

    assert players.playing() == Track(
        "Vlc",
        "Song",
        "Band, Guest",
        "Album",
        "https://a.example/c.jpg",
        position=30,
        length=200,
        speed=1.5,
    )


def test_the_player_that_started_last_wins_until_it_pauses(
    open_player: Open, players: LinuxPlayers
):
    playing, paused = ("s", "Playing"), ("s", "Paused")
    first = open_player("a")
    second = open_player("b", PlaybackStatus=paused)
    assert [track.playing for track in players.tracks().values()] == [True, False]

    def shown() -> str | None:
        track = players.playing()
        return track and track.player

    assert shown() == "A"
    second.player["PlaybackStatus"] = playing
    assert [shown(), shown()] == ["B", "B"]
    first.player["PlaybackStatus"] = paused
    assert shown() == "B"
    first.player["PlaybackStatus"] = playing
    assert shown() == "A"


def test_wrong_and_missing_metadata_leaves_the_rest(open_player: Open, players: LinuxPlayers):
    open_player(
        "odd",
        Rate=("d", 0.0),
        Metadata=(
            "a{sv}",
            {
                "xesam:title": ("i", 7),
                "xesam:artist": ("s", "Band"),
                "xesam:album": ("as", ["Album"]),
                "mpris:artUrl": ("s", "file:///tmp/cover.jpg"),
                "mpris:length": ("t", 200_000_000),
            },
        ),
    )
    open_player("wrong", Metadata=("s", "none")).root.clear()
    open_player("silent", PlaybackStatus=("i", 1))

    assert players.tracks() == {
        "org.mpris.MediaPlayer2.odd": Track("Odd", artist="Band", position=30, length=200),
        "org.mpris.MediaPlayer2.wrong": Track("wrong", position=30),
    }


def test_browsers_mirrors_and_players_that_stopped_are_left_out(
    open_player: Open, players: LinuxPlayers
):
    open_player("firefox.instance_1_42")
    open_player("playerctld")
    open_player("vlc", PlaybackStatus=("s", "Stopped"))

    assert players.tracks() == {}


def test_a_player_that_hangs_or_closes_does_not_stop_the_others(
    open_player: Open, players: LinuxPlayers, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(linux, "TIMEOUT", 0.2)
    open_player("a").hangs = True
    other = open_player("b")
    track = players.playing()
    assert track is not None
    assert track.player == "B"

    other.close()
    assert players.playing() is None


def test_a_lost_bus_is_a_problem(
    daemon: subprocess.Popen[str], players: LinuxPlayers, open_player: Open
):
    open_player("vlc")
    assert players.playing() is not None
    daemon.kill()
    daemon.wait()

    with pytest.raises(PlayerError, match="lost the D-Bus session"):
        players.playing()

    with pytest.raises(PlayerError, match="no D-Bus session"):
        players.playing()


@pytest.mark.parametrize("address", [None, "tcp:host=localhost,port=1", "nonsense"])
def test_a_desktop_without_a_bus_is_a_problem(address: str | None, monkeypatch: pytest.MonkeyPatch):
    if address is None:
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    else:
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)

    with pytest.raises(PlayerError, match="no D-Bus session"):
        LinuxPlayers().playing()
