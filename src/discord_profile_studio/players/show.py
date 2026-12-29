import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from threading import Event, Thread

from discord_profile_studio.core.exceptions import (
    PlayerError,
    RpcError,
    StudioError,
    ValidationError,
)
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.validation import MAX_TEXT, MIN_TEXT, validate_client_id
from discord_profile_studio.players.base import Players, Track
from discord_profile_studio.players.factory import connect
from discord_profile_studio.rpc.source import Message, PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository

PERIOD = 2.0
# A seek, a short pause or the next track does not end the presence
GRACE = 10.0
# Seconds that a time may move by rounding and buffering, a seek moves it by more
NEAR = 2

log = get(__name__)


@dataclass(frozen=True, slots=True)
class Status:
    # False before the start, after the end, and after a problem that ended it
    running: bool = False
    # What plays now, None when nothing does
    track: Track | None = None
    # Discord has the presence, which stays for GRACE seconds after track became None
    shown: bool = False
    # What is wrong now, or why it ended when running is False. Empty when all is well
    problem: str = ""


# Shows what a desktop player plays, with the look of a favourite. One object for each start
class PlayerPresence:
    def __init__(
        self,
        repository: FavouriteRepository,
        favourite: str,
        *,
        source: PresenceSource | None = None,
        players: Callable[[], Players] = connect,
        clock: Callable[[], float] = time.time,
    ) -> None:
        # Replaced as a whole, so any thread can read it at any time
        self.status: Status = Status()
        self.repository: FavouriteRepository = repository
        self._favourite: str = favourite
        self._source: PresenceSource = source or PresenceSource(repository)
        self._connect: Callable[[], Players] = players
        self._clock: Callable[[], float] = clock
        self._sent: Message | None = None
        self._problem: str = ""
        self._idle: int = 0
        self._stopped: Event = Event()
        self._thread: Thread = Thread(target=self._run, daemon=True, name="dps-players")

    def start(self) -> None:
        self.status = Status(running=True)
        self._thread.start()

    # Returns at once unless it is told to wait. The presence is gone when status.running is False
    def stop(self, wait: float = 0) -> None:
        self._stopped.set()

        if self._thread.is_alive():
            self._thread.join(wait)

    def _run(self) -> None:
        problem = ""

        try:
            self._watch()
        except StudioError as e:
            problem = str(e)
        except Exception as e:
            log.exception("the presence of the players ended")
            problem = f"{type(e).__name__}: {e}"
        finally:
            self._source.close()
            self.status = Status(problem=problem)

    def _watch(self) -> None:
        # Now, not when the first track plays
        client_id = self.repository.get(self._favourite).presence.client_id

        if problem := validate_client_id(client_id):
            msg = f"client_id: {problem}"
            raise ValidationError(msg)

        with closing(self._connect()) as players:
            while not self._stopped.is_set():
                self.poll(players)
                self._stopped.wait(PERIOD)

    # One look at the players, for the thread
    def poll(self, players: Players) -> None:
        try:
            track, problem = players.playing(), ""
        except PlayerError as e:
            track, problem = None, str(e)

        if track is None:
            self._idle += 1

            if self._sent is not None and self._idle * PERIOD > GRACE:
                self._source.clear()
                self._sent, self._problem = None, ""
        else:
            self._idle = 0

            # A player whose clock stands still would move the start with each poll
            if track != self.status.track:
                self._show(track)

        shown = self._source.shown

        if shown:
            self._problem = ""

        self.status = Status(
            running=True, track=track, shown=shown, problem=problem or self._problem
        )

    def _show(self, track: Track) -> None:
        changes = describe(track, self._clock())

        if self._sent is not None and same(changes, self._sent):
            return

        self._sent = changes

        try:
            self._problem = self._source.show(self._favourite, changes).get("warning", "")
        except RpcError as e:
            # The track before must not stay in place of a refused one
            self._source.clear()
            self._problem = str(e)


# describe and same follow describe.js of the browser extension
def describe(track: Track, now: float) -> Message:
    changes: Message = {"details": _clip(track.title) or _clip(track.player)}

    if artist := _clip(track.artist):
        changes["state"] = artist

    if track.artwork:
        changes["large_image"] = {"key": track.artwork, "text": _clip(track.album)}

    if track.position is not None:
        start = round(now - track.position / track.speed)
        changes["timestamps"] = {"mode": "custom", "start": start}

        if track.length:
            end = round(start + track.length / track.speed)
            changes["timestamps"]["end"] = max(start + 1, end)

    return changes


def same(a: Message, b: Message) -> bool:
    s, t = (changes.get("timestamps", {}) for changes in (a, b))
    near = all(_near(s.get(key), t.get(key)) for key in ("start", "end"))
    return near and {**a, "timestamps": None} == {**b, "timestamps": None}


def _near(a: int | None, b: int | None) -> bool:
    return a == b if a is None or b is None else abs(a - b) <= NEAR


def _clip(text: str) -> str:
    kept = text.strip()[:MAX_TEXT].strip()
    return kept if len(kept) >= MIN_TEXT else ""
