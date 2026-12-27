import math
import time
from collections.abc import Callable
from typing import Any

from discord_profile_studio.core.exceptions import (
    DiscordBusyError,
    DiscordUnavailableError,
    StudioError,
)
from discord_profile_studio.core.logging import get
from discord_profile_studio.models.presence import ActivityType, Presence
from discord_profile_studio.rpc.client import PresenceClient
from discord_profile_studio.rpc.session import CHANGES, PERIOD, Budget, PresenceSession

type Message = dict[str, Any]

INTERVAL = 15.0

log = get(__name__)


def _session() -> PresenceSession:
    return PresenceSession(PresenceClient(""), INTERVAL)


# Discord's client sends only one of the two, read from its code in December 2026: one Playing
# activity, the newest, and one of the same type, application and name. It has no maximum
def clash(one: Presence, other: Presence) -> bool:
    if one.activity_type is not other.activity_type:
        return False

    return one.activity_type is ActivityType.PLAYING or (
        (one.client_id, one.name.strip()) == (other.client_id, other.name.strip())
    )


# All presences of one program, by name
class Presences:
    def __init__(self, session: Callable[[], PresenceSession] = _session) -> None:
        self.session: Callable[[], PresenceSession] = session
        self.budget: Budget = Budget()
        self.sessions: dict[str, PresenceSession] = {}

    @property
    def connected(self) -> bool:
        return any(session.client.connected for session in self.sessions.values())

    # Shows it beside the others, and in place of those that Discord would hide because of it
    def show(self, name: str, presence: Presence) -> Message:
        place = name if name in self.sessions else self._place(name, presence)
        session = self.sessions.get(place)

        if session is None:
            session = self.session()
            session.budget = self.budget
        elif place == name and session.shown and presence == session.current:
            # Sent again it would restart a "since update" timer
            return {"shown": True}

        reply: Message = {"shown": True}

        if delay := self.budget.delay():
            session.hold(presence)
            limit = f"Discord takes {CHANGES} changes in {PERIOD:.0f} seconds"
            reply = {"shown": False, "warning": f"{limit}; it shows in {math.ceil(delay)} s"}
        else:
            try:
                session.apply(presence)
            except DiscordBusyError as e:
                reply = {"shown": False, "warning": f"{e}; it shows once Discord answers"}
            except DiscordUnavailableError as e:
                reply = {"shown": False, "warning": f"{e}; it shows once Discord is running"}
            except StudioError:
                if place not in self.sessions:
                    session.stop()

                raise

        replaced: list[str] = []

        if place != name:
            del self.sessions[place]
            replaced.append(place)

        self.sessions[name] = session
        replaced += self._replace(name, held=bool(delay))

        if replaced:
            reply["replaced"] = replaced

        return reply

    # Where it goes: to the one whose place it takes, when both have the same application. That
    # keeps the connection, and Discord limits new ones
    def _place(self, name: str, presence: Presence) -> str:
        for other, session in self.sessions.items():
            current = session.current

            if (
                current is not None
                and current.client_id == presence.client_id
                and clash(presence, current)
            ):
                return other

        return name

    # The names that ended
    def stop(self, name: str | None = None) -> list[str]:
        names = [each for each in self.sessions if name in {None, each}]

        for each in names:
            self.sessions.pop(each).stop()

        return names

    # Seconds until one of them has something to send
    def pause(self) -> float:
        return min(map(self._wait, self.sessions.values()), default=INTERVAL)

    def _wait(self, session: PresenceSession) -> float:
        wait = 0.0 if session.held else max(0.0, session.due - time.monotonic())

        # A restarted Discord counts each presence as a change
        if session.held or not session.client.connected:
            wait = max(wait, self.budget.delay())

        return wait

    # Sends the one that waits the longest. The others are due at once after it, so a program can
    # answer between two of them when Discord is silent
    def refresh(self) -> None:
        if not self.sessions or self.pause():
            return

        name, session = min(self.sessions.items(), key=lambda each: self._order(each[1]))
        held = session.held

        try:
            session.refresh()
        except StudioError as e:
            log.info("%s", e)

        if held:
            self._replace(name)

    def _order(self, session: PresenceSession) -> tuple[float, float]:
        return self._wait(session), session.due

    def _replace(self, name: str, *, held: bool = False) -> list[str]:
        presence = self.sessions[name].current
        hidden = [
            other
            for other, session in self.sessions.items()
            if other != name
            and (session.held or not held)
            and presence is not None
            and session.current is not None
            and clash(presence, session.current)
        ]

        for other in hidden:
            self.sessions.pop(other).stop()

        return hidden
