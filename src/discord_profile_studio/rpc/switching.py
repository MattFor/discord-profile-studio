import time
from collections.abc import Callable, Sequence
from datetime import datetime

from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.models import Favourite
from discord_profile_studio.models.presence import When
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.rpc.presences import clash
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import programs


def _now() -> str:
    return datetime.now().astimezone().strftime("%H:%M")


# HH:MM compares like the time it stands for. An end before the start is on the next day
def within(start: str, end: str, now: str) -> bool:
    start, end = start or "00:00", end or "24:00"

    if start <= end:
        return start <= now < end

    return now >= start or now < end


def holds(when: When, running: set[str], now: str) -> bool:
    if when.program and programs.plain(when.program) not in running:
        return False

    return within(when.start, when.end, now)


# A program says more than a time of day, and a time more than taking turns
def rank(when: When) -> int:
    if when.program:
        return 3

    return 2 if when.start or when.end else int(when.rotate)


# The names of the favourites for this moment, the most special first. Those that Discord cannot
# show beside a better one are left out
def choose(favourites: Sequence[Favourite], running: set[str], now: str, turn: int) -> list[str]:
    fitting = [
        favourite
        for favourite in favourites
        if rank(favourite.presence.when) and holds(favourite.presence.when, running, now)
    ]
    chosen: list[Favourite] = []

    for level in (3, 2, 1):
        group = [favourite for favourite in fitting if rank(favourite.presence.when) == level]
        turning = [favourite for favourite in group if favourite.presence.when.rotate]
        fixed = [favourite for favourite in group if not favourite.presence.when.rotate]

        for favourite in [*turning[turn % (len(turning) or 1) :][:1], *fixed]:
            if not any(clash(favourite.presence, other.presence) for other in chosen):
                chosen.append(favourite)

    return [favourite.name for favourite in chosen]


# Shows the favourites that fit. It acts only when that changes, so a presence that was started or
# stopped by hand stays as it is until then
class Switcher:
    def __init__(
        self,
        repository: FavouriteRepository,
        presence: BackgroundPresence,
        running: Callable[[], set[str]] = programs.running,
        now: Callable[[], str] = _now,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.repository: FavouriteRepository = repository
        self.presence: BackgroundPresence = presence
        self.running: Callable[[], set[str]] = running
        self.now: Callable[[], str] = now
        self.clock: Callable[[], float] = clock
        self.minutes: int = 10
        self.chosen: list[str] = []

    def usable(self) -> bool:
        return any(rank(favourite.presence.when) for favourite in self.repository.all())

    # The names of the favourites that it shows from now on
    def step(self) -> list[str]:
        favourites = self.repository.all()
        wanted = any(favourite.presence.when.program for favourite in favourites)
        turn = int(self.clock() / (60 * self.minutes))
        chosen = choose(favourites, self.running() if wanted else set(), self.now(), turn)

        if chosen == self.chosen:
            return []

        # Kept before it is shown: one that Discord refuses is not tried again every few seconds
        previous, self.chosen = self.chosen, chosen

        started = [name for name in chosen if name not in previous]
        problem: StudioError | None = None

        for name in started:
            try:
                self.presence.show(name)
            except StudioError as e:
                problem = problem or e

        # After the new ones, so the runner does not end in between
        if ended := [name for name in previous if name not in chosen]:
            status = self.presence.status()

            for name in ended:
                if status is not None and name in status.names:
                    self.presence.stop(name)

        if problem is not None:
            raise problem

        return started
