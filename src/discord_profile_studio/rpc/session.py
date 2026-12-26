import time
from collections import deque
from contextlib import suppress

from discord_profile_studio.core.exceptions import DiscordUnavailableError, RpcError
from discord_profile_studio.models.presence import Presence
from discord_profile_studio.rpc.client import PresenceClient
from discord_profile_studio.rpc.payload import to_payload

# Discord takes this many changes in this many seconds
CHANGES = 5
PERIOD = 20.0


class PresenceSession:
    def __init__(self, client: PresenceClient, interval: float = 15.0) -> None:
        self.client = client
        self.interval = interval
        self.current: Presence | None = None
        self.started = self.updated = int(time.time())
        self._sent: deque[float] = deque(maxlen=CHANGES)

    # Seconds until Discord takes another change
    def delay(self) -> float:
        if len(self._sent) < CHANGES:
            return 0.0

        return max(0.0, self._sent[0] + PERIOD - time.monotonic())

    # The next refresh shows it
    def hold(self, presence: Presence) -> None:
        self.current, self.updated = presence, int(time.time())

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
        if self.current is None:
            return

        if self.client.client_id != self.current.client_id:
            self.client.close()
            self.client.client_id = self.current.client_id

        if not self.client.connected:
            self.client.connect()

        payload = to_payload(
            self.current,
            started=self.started,
            connected=self.client.connected_at,
            updated=self.updated,
            now=int(time.time()),
        )
        self._sent.append(time.monotonic())
        self.client.update(payload)

    # Discord drops the presence with the connection
    def stop(self) -> None:
        self.current = None
        self.client.close()
