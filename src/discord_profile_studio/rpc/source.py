import json
from dataclasses import replace
from threading import Event, Lock, Thread
from typing import cast

from discord_profile_studio.core.exceptions import StudioError, ValidationError
from discord_profile_studio.core.validation import validate_presence
from discord_profile_studio.rpc.presences import Message, Presences
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import presence_from_dict


# The presences of another program: a browser extension, an MCP client, a script.
# They show next to the favourites, and end with the program
class PresenceSource:
    def __init__(self, repository: FavouriteRepository, presences: Presences | None = None) -> None:
        self.repository: FavouriteRepository = repository
        self.presences: Presences = presences or Presences()
        self._lock: Lock = Lock()
        self._wake: Event = Event()
        self._stopped: bool = False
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

    # Discord had all of them when it was last asked
    @property
    def shown(self) -> bool:
        sessions = self.presences.sessions.values()
        return bool(sessions) and all(session.shown for session in sessions)

    # The favourite gives the client ID and the look, changes replaces whole fields of it. Each
    # name is a presence of its own
    def show(self, favourite: str | None, changes: Message, name: str = "") -> Message:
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
            reply = self.presences.show(name, presence)

        # The new one can be due before the others
        self._wake.set()
        return reply

    # All of them without a name
    def clear(self, name: str | None = None) -> None:
        with self._lock:
            self.presences.stop(name)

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
                name = message.get("id", "")

                if changes is None:
                    changes = {}

                if not isinstance(favourite, str | None) or not isinstance(changes, dict):
                    msg = "favourite must be a string and presence an object"
                    raise ValidationError(msg)

                if not isinstance(name, str):
                    msg = "id must be a string"
                    raise ValidationError(msg)

                return self.show(favourite, cast("Message", changes), name)
            case "clear":
                name = message.get("id")

                if not isinstance(name, str | None):
                    msg = "id must be a string"
                    raise ValidationError(msg)

                self.clear(name)
                return {"shown": False}
            case "favourites":
                return {"favourites": [favourite.name for favourite in self.repository.all()]}
            case other:
                msg = f"unknown command {other!r}"
                raise ValidationError(msg)

    # Resending notices a restarted Discord and shows the presences there again
    def _keep(self) -> None:
        while not self._stopped:
            with self._lock:
                pause = self.presences.pause()

            # Awake early when a presence came: the pause is another one then
            if self._wake.wait(pause):
                self._wake.clear()
                continue

            with self._lock:
                self.presences.refresh()
