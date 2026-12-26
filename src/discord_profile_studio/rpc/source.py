import json
import math
from dataclasses import replace
from threading import Event, Lock, Thread
from typing import Any, cast

from discord_profile_studio.core.exceptions import (
    DiscordUnavailableError,
    StudioError,
    ValidationError,
)
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.validation import validate_presence
from discord_profile_studio.rpc.client import PresenceClient
from discord_profile_studio.rpc.session import CHANGES, PERIOD, PresenceSession
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import presence_from_dict

type Message = dict[str, Any]

log = get(__name__)


# The presence of another program: a browser extension, an MCP client, a script.
# It has its own connection to Discord, so it shows next to a favourite and ends with the program
class PresenceSource:
    def __init__(
        self, repository: FavouriteRepository, session: PresenceSession | None = None
    ) -> None:
        self.repository: FavouriteRepository = repository
        self.session: PresenceSession = session or PresenceSession(PresenceClient(""))
        self._lock: Lock = Lock()
        self._wake: Event = Event()
        self._stopped: bool = False
        # The current presence waits until Discord takes another change
        self._held: bool = False
        Thread(target=self._keep, daemon=True, name="dps-source").start()

    def answer_text(self, text: bytes) -> Message:
        try:
            request: object = json.loads(text)
        except (ValueError, RecursionError) as e:
            return {"error": f"not valid JSON: {e}"}

        return self.answer(request)

    # One JSON request, one JSON reply: the protocol in docs/sources.md
    def answer(self, request: object) -> Message:
        try:
            return self._answer(request)
        except (StudioError, RecursionError) as e:
            return {"error": str(e)}

    # Discord had the current presence when it was last asked
    @property
    def shown(self) -> bool:
        return self.session.client.connected and not self._held

    # The favourite gives the client ID and the look, changes replaces whole fields of it
    def show(self, favourite: str | None, changes: Message) -> Message:
        presence = presence_from_dict(changes)

        if favourite is not None:
            stored = self.repository.get(favourite).presence
            presence = replace(stored, **{key: getattr(presence, key) for key in changes})

        # The rest of the favourite is left to Discord, as when the studio shows it
        problems = [
            f"{path}: {text}"
            for path, text in validate_presence(presence).items()
            if path.partition(".")[0] in {"client_id", *changes}
        ]

        if problems:
            raise ValidationError("; ".join(problems))

        with self._lock:
            # Sent again it would restart a "since update" timer
            if self.shown and presence == self.session.current:
                return {"shown": True}

            if delay := self.session.delay():
                self.session.hold(presence)
                self._held = True
                self._wake.set()
                limit = f"Discord takes {CHANGES} changes in {PERIOD:.0f} seconds"
                return {"shown": False, "warning": f"{limit}; it shows in {math.ceil(delay)} s"}

            self._held = False

            try:
                self.session.apply(presence)
            except DiscordUnavailableError as e:
                return {"shown": False, "warning": f"{e}; it shows once Discord is running"}

        return {"shown": True}

    def clear(self) -> None:
        with self._lock:
            self._held = False
            self.session.stop()

    def close(self) -> None:
        self._stopped = True
        self._wake.set()
        self.clear()

    def _answer(self, request: object) -> Message:
        if not isinstance(request, dict):
            msg = "expected a JSON object"
            raise ValidationError(msg)

        message = cast("Message", request)

        match message.get("cmd"):
            case "show":
                favourite, changes = message.get("favourite"), message.get("presence")

                if changes is None:
                    changes = {}

                if not isinstance(favourite, str | None) or not isinstance(changes, dict):
                    msg = "favourite must be a string and presence an object"
                    raise ValidationError(msg)

                return self.show(favourite, cast("Message", changes))
            case "clear":
                self.clear()
                return {"shown": False}
            case "favourites":
                return {"favourites": [favourite.name for favourite in self.repository.all()]}
            case other:
                msg = f"unknown command {other!r}"
                raise ValidationError(msg)

    # Resending notices a restarted Discord and shows the presence there again
    def _keep(self) -> None:
        while not self._stopped:
            with self._lock:
                pause = self.session.delay() if self._held else self.session.interval

            # Awake early when a presence is held: the pause is another one then
            if self._wake.wait(pause):
                self._wake.clear()
                continue

            with self._lock:
                if self.session.delay():
                    continue

                self._held = False

                try:
                    self.session.refresh()
                except StudioError as e:
                    log.info("%s", e)
