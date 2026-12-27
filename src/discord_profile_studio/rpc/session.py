import time
from collections import deque
from contextlib import suppress
from typing import Any

from discord_profile_studio.core.exceptions import (
    DiscordBusyError,
    DiscordUnavailableError,
    RpcError,
)
from discord_profile_studio.models.presence import Presence
from discord_profile_studio.rpc.client import PresenceClient
from discord_profile_studio.rpc.payload import to_payload

# Discord takes this many changes in this many seconds, counted over all presences of the account
CHANGES = 5
PERIOD = 20.0
# Seconds between two tries of a presence that Discord keeps refusing
LONGEST = 300.0
DOUBLINGS = 10
# Seconds between two looks for the answer to a connection that waits
LOOK = 1.0


class Budget:
    def __init__(self) -> None:
        self._spent: deque[float] = deque(maxlen=CHANGES)

    def spend(self) -> None:
        self._spent.append(time.monotonic())

    # Seconds until Discord takes another change
    def delay(self) -> float:
        if len(self._spent) < CHANGES:
            return 0.0

        return max(0.0, self._spent[0] + PERIOD - time.monotonic())


# One presence and its connection. Discord keeps one activity for each connection
class PresenceSession:
    def __init__(self, client: PresenceClient, interval: float = 15.0) -> None:
        self.client = client
        self.interval = interval
        self.budget = Budget()
        self.current: Presence | None = None
        self.started = self.updated = int(time.time())
        # Waits until Discord takes another change
        self.held = False
        # When the next refresh is due
        self.due = 0.0
        self._refused = 0
        self._sent: dict[str, Any] | None = None

    # Discord had it when it was last asked
    @property
    def shown(self) -> bool:
        return self.client.connected and not self.held

    # The next refresh shows it
    def hold(self, presence: Presence) -> None:
        self.current, self.updated, self.held = presence, int(time.time()), True

    def apply(self, presence: Presence) -> None:
        previous = self.current, self.updated
        self.hold(presence)

        try:
            self.refresh()
        except DiscordUnavailableError:
            raise  # Kept, refresh shows it once Discord is back
        except RpcError:
            self.current, self.updated = previous

            # The refused one may have replaced the connection of the presence before it
            with suppress(RpcError):
                self.refresh()

            raise

    # Resending also notices a restarted Discord and reconnects to it
    def refresh(self) -> None:
        self.held = False

        if self.current is None:
            return

        try:
            self._send(self.current)
        except DiscordBusyError:
            self.due = time.monotonic() + LOOK
            raise
        except DiscordUnavailableError:
            self._later(0)
            raise
        except RpcError:
            self._later(self._refused + 1)
            raise

        self._later(0)

    # Discord drops the presence with the connection
    def stop(self) -> None:
        self.current, self.held = None, False
        self.client.close()

    # Each refusal in a row doubles the wait
    def _later(self, refused: int) -> None:
        self._refused = min(refused, DOUBLINGS)
        self.due = time.monotonic() + min(self.interval * 2**self._refused, LONGEST)

    def _send(self, presence: Presence) -> None:
        if self.client.client_id != presence.client_id:
            self.client.close()
            self.client.client_id = presence.client_id

        if not self.client.connected:
            self._sent = None
            self.client.connect()

        payload = to_payload(
            presence,
            started=self.started,
            connected=self.client.connected_at,
            updated=self.updated,
            now=int(time.time()),
        )

        # Discord ignores one that is the same, so it costs nothing
        if payload != self._sent:
            self.budget.spend()

        self.client.update(payload)
        self._sent = payload
