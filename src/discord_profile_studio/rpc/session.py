import time

from discord_profile_studio.core.exceptions import DiscordUnavailableError, RpcError
from discord_profile_studio.models.presence import Presence
from discord_profile_studio.rpc.client import PresenceClient
from discord_profile_studio.rpc.payload import to_payload


class PresenceSession:
    def __init__(self, client: PresenceClient, interval: float = 15.0) -> None:
        self.client = client
        self.interval = interval
        self.current: Presence | None = None
        self.started = self.updated = int(time.time())

    def apply(self, presence: Presence) -> None:
        previous = self.current, self.updated
        self.current, self.updated = presence, int(time.time())

        try:
            self.refresh()
        except DiscordUnavailableError:
            raise  # Kept, refresh shows it once Discord is back
        except RpcError:
            self.current, self.updated = previous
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
        self.client.update(payload)

    # Discord drops the presence with the connection
    def stop(self) -> None:
        self.current = None
        self.client.close()
