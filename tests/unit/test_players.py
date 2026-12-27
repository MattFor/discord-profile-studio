import json
import shutil
import subprocess
import sys
import types
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.core.exceptions import PlayerError, RpcError
from discord_profile_studio.models import Favourite
from discord_profile_studio.players import PlayerPresence, Players, Track, connect, macos, show
from discord_profile_studio.players.base import LONGEST, artwork, is_browser, seconds, text
from discord_profile_studio.players.show import describe, same
from discord_profile_studio.rpc import Presences, PresenceSession
from discord_profile_studio.rpc.source import PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.unit.test_presence_session import FakeClient
from tests.unit.test_source import CLIENT_ID, wait_for

NODE = shutil.which("node")
NOW = 1_000_000.0
SONG = Track("VLC", "Song", "Band", "Album", "https://a.example/c.jpg", position=30, length=200)


class FakePlayers(Players):
    def __init__(self, **tracks: Track) -> None:
        super().__init__()
        self.open: dict[str, Track] = tracks
        self.error: Exception | None = None
        self.closed: bool = False

    def tracks(self) -> dict[str, Track]:
        if self.error is not None:
            raise self.error

        return self.open

    def close(self) -> None:
        self.closed = True


def test_the_player_that_started_last_is_shown():
    a, b = Track("A"), Track("B")
    players = FakePlayers(a=a, b=replace(b, playing=False))

    assert players.playing() == a
    players.open["b"] = b
    assert players.playing() == b
    # The order in which a system lists them changes nothing
    players.open = {"b": b, "a": a}
    assert players.playing() == b
    players.open["b"] = replace(b, playing=False)
    assert players.playing() == a
    players.open = {}
    assert players.playing() is None


@pytest.mark.parametrize(
    "name",
    [
        "org.mpris.MediaPlayer2.firefox.instance_1_42",
        "org.mpris.MediaPlayer2.chromium.instance42",
        "org.mpris.MediaPlayer2.plasma-browser-integration",
        "Microsoft Edge",
        "MSEdge",
        "Chrome._crx_abc",
        "Brave",
        "OperaStable",
        "Vivaldi.ABC",
    ],
)
def test_browsers_are_left_to_the_extension(name: str):
    assert is_browser(name)


@pytest.mark.parametrize("name", ["Spotify.exe", "VLC media player", "Chromecast", "Operator"])
def test_other_players_are_no_browsers(name: str):
    assert not is_browser(name)


def test_wrong_values_of_a_player_count_as_missing():
    assert [text(value) for value in (None, 3, b"x", ["x"], " x ")] == ["", "", "", "", "x"]
    wrong = (None, True, "3", -1, float("nan"), float("inf"), 2**63, LONGEST)
    assert [seconds(value) for value in wrong] == [None] * len(wrong)
    assert seconds(1500, 1000) == 1.5


@pytest.mark.parametrize(
    "link",
    [
        "file:///tmp/a.jpg",
        "http://a.example/a.jpg",
        "https://a b/c.jpg",
        "https://[",
        "https://",
        f"https://a.example/{'a' * 256}",
        None,
    ],
)
def test_only_artwork_that_discord_can_load_counts(link: object):
    assert artwork(link) == ""


def test_a_track_becomes_the_fields_that_the_extension_sends():
    assert describe(SONG, NOW) == {
        "details": "Song",
        "state": "Band",
        "large_image": {"key": "https://a.example/c.jpg", "text": "Album"},
        "timestamps": {"mode": "custom", "start": 999_970, "end": 1_000_170},
    }


def test_what_a_player_does_not_tell_stays_as_in_the_favourite():
    assert describe(Track("VLC"), NOW) == {"details": "VLC"}


def test_texts_fit_the_limits_and_the_speed_moves_the_times():
    track = Track("VLC", "x" * 200, "y", position=30, length=60, speed=2)

    assert describe(track, NOW) == {
        "details": "x" * 128,
        "timestamps": {"mode": "custom", "start": 999_985, "end": 1_000_015},
    }


def test_a_stream_has_no_end():
    assert describe(Track("VLC", "Radio", position=5), NOW)["timestamps"] == {
        "mode": "custom",
        "start": 999_995,
    }


def test_only_a_change_that_shows_counts():
    sent = describe(SONG, NOW)

    assert same(describe(SONG, NOW + 2), sent)
    assert not same(describe(SONG, NOW + 3), sent)
    assert not same(describe(replace(SONG, position=None), NOW), sent)
    assert not same(describe(replace(SONG, length=300), NOW), sent)
    assert not same(describe(replace(SONG, title="Next"), NOW), sent)


class Clock:
    now: float = NOW

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def players() -> FakePlayers:
    return FakePlayers(vlc=SONG)


@pytest.fixture
def now() -> Clock:
    return Clock()


@pytest.fixture
def presence(
    store: Path, favourite: Favourite, client: FakeClient, players: FakePlayers, now: Clock
) -> Iterator[PlayerPresence]:
    favourite.presence.client_id = CLIENT_ID
    repository = FavouriteRepository(store)
    repository.add(favourite)
    source = PresenceSource(repository, Presences(lambda: PresenceSession(client, interval=0.02)))
    presence = PlayerPresence(
        repository, "Coding", source=source, players=lambda: players, clock=now
    )
    yield presence
    presence.stop(wait=5)
    source.close()


# Polls as the thread does, with the player and the clock moved on by hand
def poll(presence: PlayerPresence, players: FakePlayers, now: Clock, times: int = 1) -> None:
    for _ in range(times):
        presence.poll(players)
        now.now += show.PERIOD

        for key, track in players.open.items():
            if track.playing and track.position is not None:
                players.open[key] = replace(track, position=track.position + show.PERIOD)


def test_a_track_is_sent_once_with_the_look_of_the_favourite(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    poll(presence, players, now, 10)

    assert len(client.sent) == 1
    assert client.sent[0]["name"] == "Studio"
    assert client.sent[0]["details"] == "Song"
    assert client.sent[0]["timestamps"] == {"start": 999_970, "end": 1_000_170}
    assert presence.status.shown
    assert presence.status.track is not None
    assert presence.status.track.title == "Song"
    assert presence.status.problem == ""


def test_a_seek_and_the_next_track_are_sent(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    poll(presence, players, now)
    players.open["vlc"] = replace(SONG, position=150)
    poll(presence, players, now)
    players.open["vlc"] = replace(SONG, title="Next", position=0)
    poll(presence, players, now)

    assert [sent["details"] for sent in client.sent] == ["Song", "Song", "Next"]


def test_a_player_whose_clock_stands_still_is_sent_once(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    for _ in range(10):
        presence.poll(players)
        now.now += show.PERIOD

    assert len(client.sent) == 1


def test_a_long_pause_clears_the_presence_and_play_shows_it_again(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    poll(presence, players, now)
    playing = players.open["vlc"]
    players.open["vlc"] = replace(playing, playing=False)
    poll(presence, players, now, 5)

    assert client.connected
    assert presence.status.track is None
    assert presence.status.shown

    poll(presence, players, now)

    assert not client.connected
    assert not presence.status.shown

    players.open["vlc"] = playing
    poll(presence, players, now)

    assert client.connected
    assert len(client.sent) == 2


def test_a_player_that_closes_ends_as_a_pause_does(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    poll(presence, players, now)
    players.open = {}
    poll(presence, players, now, 6)

    assert not client.connected


def test_a_system_that_does_not_answer_is_a_problem_until_it_does(
    presence: PlayerPresence, players: FakePlayers, now: Clock
):
    players.error = PlayerError("no D-Bus session")
    poll(presence, players, now)
    assert presence.status.running
    assert presence.status.problem == "no D-Bus session"

    players.error = None
    poll(presence, players, now)
    assert presence.status.problem == ""
    assert presence.status.shown


def test_it_waits_for_discord_and_shows_the_track_then(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    client.reachable = False
    poll(presence, players, now)
    assert not presence.status.shown
    assert "Discord is not running" in presence.status.problem

    client.reachable = True
    wait_for(lambda: bool(client.sent))
    poll(presence, players, now)
    assert presence.status.shown
    assert presence.status.problem == ""


def test_a_refused_track_does_not_leave_the_one_before(
    presence: PlayerPresence, players: FakePlayers, now: Clock, client: FakeClient
):
    poll(presence, players, now)
    client.failure = RpcError("Discord rejected the presence")
    players.open["vlc"] = replace(SONG, title="Next")
    poll(presence, players, now, 3)

    assert not client.connected
    assert presence.status.problem == "Discord rejected the presence"

    client.failure = None
    players.open["vlc"] = SONG
    poll(presence, players, now)
    assert presence.status.shown


def test_the_thread_shows_and_stops_at_once(
    presence: PlayerPresence, players: FakePlayers, client: FakeClient
):
    assert not presence.status.running
    presence.start()
    wait_for(lambda: presence.status.shown)
    assert presence.status.running

    presence.stop()
    wait_for(lambda: not presence.status.running)

    assert not client.connected
    assert players.closed
    assert presence.status == show.Status()


def test_a_missing_favourite_ends_it_with_the_reason(presence: PlayerPresence):
    presence.repository.rename("Coding", "Other")
    presence.start()
    wait_for(lambda: not presence.status.running)

    assert "Coding" in presence.status.problem


def test_a_favourite_renamed_while_it_shows_ends_it_at_the_next_track(
    presence: PlayerPresence,
    players: FakePlayers,
    client: FakeClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(show, "PERIOD", 0.01)
    presence.start()
    wait_for(lambda: presence.status.shown)
    presence.repository.rename("Coding", "Other")
    players.open["vlc"] = replace(SONG, title="Next")
    wait_for(lambda: not presence.status.running)

    assert "Coding" in presence.status.problem
    assert not client.connected


def test_a_favourite_without_a_client_id_ends_it_before_a_track_plays(
    presence: PlayerPresence, players: FakePlayers
):
    stored = presence.repository.get("Coding")
    stored.presence.client_id = ""
    presence.repository.update(stored)
    players.open = {}
    presence.start()
    wait_for(lambda: not presence.status.running)

    assert "client_id" in presence.status.problem


def test_an_unknown_error_ends_it_with_a_reason_too(presence: PlayerPresence, players: FakePlayers):
    players.error = LookupError("surprise")
    presence.start()
    wait_for(lambda: not presence.status.running)

    assert presence.status.problem == "LookupError: surprise"
    assert players.closed


def test_another_system_has_no_players(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "freebsd14")

    with pytest.raises(PlayerError, match="freebsd14"):
        connect()


# In the shapes that the scripting dictionaries of Music and Spotify give
MUSIC = {
    "name": "Music",
    "state": "playing",
    "title": "Song",
    "artist": "Band",
    "album": "Album",
    "artwork": None,
    "position": 12.5,
    "length": 201.4,
}
SPOTIFY = {
    "name": "Spotify",
    "state": "paused",
    "title": "Other",
    "artist": "Singer",
    "album": "Single",
    "artwork": "https://i.scdn.co/image/ab67616d0000b273",
    "position": 3.25,
    "length": 214_000,
}


@pytest.fixture
def osascript(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    done = SimpleNamespace(stdout=b"[]", stderr=b"", error=None)

    def run(command: list[str], **options: object) -> SimpleNamespace:
        assert command[:4] == ["/usr/bin/osascript", "-l", "JavaScript", "-e"]
        assert options["timeout"]

        if done.error is not None:
            raise done.error

        return done

    monkeypatch.setattr(subprocess, "run", run)
    return done


def test_macos_players_answer_in_their_own_units(osascript: SimpleNamespace):
    osascript.stdout = json.dumps([MUSIC, SPOTIFY]).encode()

    assert macos.MacPlayers().tracks() == {
        "Music": Track("Music", "Song", "Band", "Album", position=12.5, length=201.4),
        "Spotify": Track(
            "Spotify",
            "Other",
            "Singer",
            "Single",
            "https://i.scdn.co/image/ab67616d0000b273",
            position=3.25,
            length=214,
            playing=False,
        ),
    }


def test_a_macos_player_with_missing_values_still_counts(osascript: SimpleNamespace):
    radio = {**MUSIC, "artist": None, "album": None, "position": None, "length": None}
    osascript.stdout = json.dumps([radio]).encode()

    assert macos.MacPlayers().tracks() == {"Music": Track("Music", "Song")}


def test_macos_says_where_to_allow_the_questions(osascript: SimpleNamespace):
    refused = {"name": "Spotify", "error": -1743, "text": "Error: Not authorized"}
    missing = {"name": "Music", "error": -2700, "text": "Error: Application can't be found."}
    osascript.stdout = json.dumps([missing, refused]).encode()

    with pytest.raises(PlayerError, match=r"questions to Spotify; .*Automation"):
        macos.MacPlayers().tracks()

    osascript.stdout = json.dumps([MUSIC, refused]).encode()
    assert list(macos.MacPlayers().tracks()) == ["Music"]

    osascript.stdout = json.dumps([missing]).encode()
    assert macos.MacPlayers().tracks() == {}


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (subprocess.TimeoutExpired("osascript", 1), "permission"),
        (FileNotFoundError("osascript"), "cannot ask"),
        (None, "a broken script"),
    ],
)
def test_a_macos_that_does_not_answer_is_a_problem(
    osascript: SimpleNamespace, error: Exception | None, problem: str
):
    osascript.error, osascript.stdout, osascript.stderr = error, b"", b"a broken script\n"

    with pytest.raises(PlayerError, match=problem):
        macos.MacPlayers().tracks()


# The applications as JavaScript for Automation gives them
FAKE_MAC = """
const property = (value) => () => value;
let asked = [];
globalThis.Application = (id) => {
    if (id === 'com.apple.Music') {
        return { running: () => false, playerState: () => asked.push(id) };
    }

    return {
        running: property(true),
        playerState: property('playing'),
        playerPosition: property(3.25),
        currentTrack: {
            name: property('Other'),
            artist: property('Singer'),
            album: property('Single'),
            artworkUrl: property('https://i.scdn.co/image/a'),
            duration: property(214000),
        },
    };
};
"""


@pytest.mark.skipif(NODE is None, reason="requires Node.js")
def test_the_macos_script_never_asks_a_player_that_does_not_run():
    script = f"{FAKE_MAC}{macos.SCRIPT}console.log(JSON.stringify([JSON.parse(run()), asked]));"
    result = subprocess.run(  # noqa: S603
        [str(NODE), "-e", script], capture_output=True, encoding="utf-8", check=True
    )
    answers, asked = json.loads(result.stdout)

    assert asked == []
    assert answers == [
        {**SPOTIFY, "state": "playing", "artwork": "https://i.scdn.co/image/a"},
    ]


@pytest.mark.skipif(NODE is None, reason="requires Node.js")
def test_the_macos_script_tells_the_error_of_a_player():
    failing = "globalThis.Application = () => { throw { errorNumber: -1743 }; };"
    script = f"{failing}{macos.SCRIPT}console.log(run());"
    result = subprocess.run(  # noqa: S603
        [str(NODE), "-e", script], capture_output=True, encoding="utf-8", check=True
    )

    assert [answer["error"] for answer in json.loads(result.stdout)] == [-1743, -1743]


class PlaybackStatus(IntEnum):
    STOPPED = 3
    PLAYING = 4
    PAUSED = 5


class Operation:
    def __init__(self, result: object, status: int = 1) -> None:
        self.result: object = result
        self.status: int = status

    def wait(self, _timeout: float) -> int:
        return self.status

    def get_results(self) -> object:
        return self.result


def session(app: str = "Spotify.exe", **changes: Any) -> SimpleNamespace:
    values: dict[str, Any] = {
        "status": PlaybackStatus.PLAYING,
        "rate": None,
        "position": 30,
        "end": 200,
        "updated": datetime.now(UTC) - timedelta(seconds=10),
        "media": Operation(SimpleNamespace(title="Song", artist="Band", album_title="Album")),
        **changes,
    }
    return SimpleNamespace(
        source_app_user_model_id=app,
        get_playback_info=lambda: SimpleNamespace(
            playback_status=values["status"], playback_rate=values["rate"]
        ),
        try_get_media_properties_async=lambda: values["media"],
        get_timeline_properties=lambda: SimpleNamespace(
            start_time=timedelta(),
            position=timedelta(seconds=values["position"]),
            end_time=timedelta(seconds=values["end"]),
            last_updated_time=values["updated"],
        ),
    )


# The parts of winrt that the module uses, and the sessions that Windows has
@pytest.fixture
def windows(mocker: MockerFixture) -> Any:
    sessions: list[object] = []
    manager = SimpleNamespace(get_sessions=lambda: sessions)
    parts: dict[str, dict[str, object]] = {
        "winrt": {},
        "winrt.runtime": {
            "ApartmentType": SimpleNamespace(MULTI_THREADED=1),
            "init_apartment": lambda _: None,
        },
        "winrt.windows": {},
        "winrt.windows.foundation": {"AsyncStatus": SimpleNamespace(COMPLETED=1)},
        "winrt.windows.media": {},
        "winrt.windows.media.control": {
            "GlobalSystemMediaTransportControlsSessionManager": SimpleNamespace(
                request_async=lambda: Operation(manager)
            ),
            "GlobalSystemMediaTransportControlsSessionPlaybackStatus": PlaybackStatus,
        },
    }
    fakes = {name: types.ModuleType(name) for name in parts}

    for name, members in parts.items():
        vars(fakes[name]).update(members)

    mocker.patch.dict(sys.modules, fakes)
    sys.modules.pop("discord_profile_studio.players.windows", None)
    from discord_profile_studio.players.windows import WindowsPlayers  # noqa: PLC0415

    return SimpleNamespace(players=WindowsPlayers(), sessions=sessions, manager=manager)


def test_a_windows_position_moves_on_from_its_last_update(windows: Any):
    windows.sessions.append(session())
    track = windows.players.playing()

    assert track.position == pytest.approx(40, abs=1)
    assert replace(track, position=None) == Track("Spotify", "Song", "Band", "Album", length=200)


def test_a_windows_position_stands_still_in_a_pause_and_stays_in_the_track(windows: Any):
    windows.sessions += [
        session("a.exe", status=PlaybackStatus.PAUSED),
        session("b.exe", position=195),
        session("c.exe", rate=2.0),
    ]
    tracks = windows.players.tracks()

    assert (tracks["a.exe"].position, tracks["a.exe"].playing) == (30, False)
    assert tracks["b.exe"].position == 200
    assert tracks["c.exe"].position == pytest.approx(50, abs=1)


def test_a_windows_player_without_a_timeline_has_no_times(windows: Any):
    windows.sessions.append(session(updated=datetime(1601, 1, 1, tzinfo=UTC), position=0, end=0))
    track = windows.players.playing()

    assert (track.position, track.length) == (None, None)


def test_windows_leaves_out_browsers_and_players_that_stopped_or_do_not_answer(windows: Any):
    windows.sessions += [
        session("Chrome"),
        session("308046B0AF4A39CB"),
        session("stopped.exe", status=PlaybackStatus.STOPPED),
        session("hangs.exe", media=Operation(None, status=0)),
    ]

    assert windows.players.tracks() == {}


def test_two_windows_of_one_player_count_as_the_one_that_plays(windows: Any):
    paused = session("vlc.exe", status=PlaybackStatus.PAUSED)
    windows.sessions += [paused, session("vlc.exe"), paused]

    assert windows.players.playing().player == "vlc"


def test_a_store_app_has_a_short_name(windows: Any):
    windows.sessions.append(session("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"))

    assert windows.players.playing().player == "Spotify"


def test_windows_without_media_sessions_is_a_problem(windows: Any):
    def refuse() -> None:
        msg = "the service is not running"
        raise OSError(msg)

    windows.manager.get_sessions = refuse

    with pytest.raises(PlayerError, match="the service is not running"):
        windows.players.tracks()
