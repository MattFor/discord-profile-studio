# The players of a Linux desktop, which serve MPRIS on the session bus
from typing import Any, cast, override

from jeepney import DBusAddress, DBusErrorResponse, Message, MessageFlag, Properties, message_bus
from jeepney.io.blocking import DBusConnection, open_dbus_connection
from jeepney.wrappers import unwrap_msg

from discord_profile_studio.core.exceptions import PlayerError
from discord_profile_studio.core.logging import get
from discord_profile_studio.players.base import (
    Players,
    Track,
    artwork,
    is_browser,
    seconds,
    text,
)

PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
# Repeats what another player says
MIRROR = f"{ROOT}.playerctld"
TIMEOUT = 1.0
MICROSECONDS = 1_000_000

log = get(__name__)


class LinuxPlayers(Players):
    def __init__(self) -> None:
        super().__init__()
        self._bus: DBusConnection | None = None

    @override
    def tracks(self) -> dict[str, Track]:
        try:
            names = self._ask(message_bus.ListNames())
            players = sorted(
                name
                for name in (cast("list[str]", names) if isinstance(names, list) else [])
                if name.startswith(f"{ROOT}.") and name != MIRROR
            )
            return {name: track for name in players if (track := self._track(name)) is not None}
        except OSError as e:
            self.close()
            msg = f"lost the D-Bus session, where the players are: {e}"
            raise PlayerError(msg) from e

    @override
    def close(self) -> None:
        bus, self._bus = self._bus, None

        if bus is not None:
            bus.close()

    def _track(self, name: str) -> Track | None:
        root = Properties(DBusAddress(PATH, bus_name=name, interface=ROOT))
        player = Properties(DBusAddress(PATH, bus_name=name, interface=f"{ROOT}.Player"))
        properties = self._ask(player.get_all())
        status = _value(properties, "PlaybackStatus")

        if status not in {"Playing", "Paused"}:
            return None

        identity = text(_open(self._ask(root.get("Identity"))))

        if is_browser(name, identity):
            return None

        metadata = _value(properties, "Metadata")
        return Track(
            player=identity or name.removeprefix(f"{ROOT}."),
            title=text(_value(metadata, "xesam:title")),
            artist=_names(_value(metadata, "xesam:artist")),
            album=text(_value(metadata, "xesam:album")),
            artwork=artwork(_value(metadata, "mpris:artUrl")),
            # Asked for alone: it changes without a signal, so some players leave it out of the rest
            position=seconds(_open(self._ask(player.get("Position"))), MICROSECONDS),
            length=seconds(_value(metadata, "mpris:length"), MICROSECONDS),
            speed=seconds(_value(properties, "Rate")) or 1.0,
            playing=status == "Playing",
        )

    # The first value of the answer, None from a player that closed, hangs or refuses
    def _ask(self, message: Message) -> object:
        if self._bus is None:
            self._bus = _connect()

        # A player that closed a moment ago must not start again
        message.header.flags = MessageFlag.no_auto_start

        try:
            body = unwrap_msg(self._bus.send_and_get_reply(message, timeout=TIMEOUT))
        except (DBusErrorResponse, TimeoutError) as e:
            log.debug("a player did not answer: %s", e)
            return None

        return body[0] if body else None


def _connect() -> DBusConnection:
    try:
        return open_dbus_connection()
    except (OSError, LookupError, RuntimeError, ValueError) as e:
        msg = f"no D-Bus session, where the players are: {e}"
        raise PlayerError(msg) from e


# jeepney gives a variant as its signature and its value
def _open(variant: object) -> object:
    return cast("tuple[Any, ...]", variant)[1] if isinstance(variant, tuple) else None


def _value(properties: object, key: str) -> object:
    if not isinstance(properties, dict):
        return None

    return _open(cast("dict[object, object]", properties).get(key))


# A list by the specification, but one text from some players
def _names(value: object) -> str:
    names = cast("list[object]", value) if isinstance(value, list) else [value]
    return ", ".join(filter(None, map(text, names)))
