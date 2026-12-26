import json
import subprocess
import sys
import time
from contextlib import closing
from queue import Empty, Queue
from typing import Any

import typer
from rich.markup import escape

from discord_profile_studio.cli.console import (
    console,
    fail,
    line,
    print_json,
    success,
    warning,
)
from discord_profile_studio.cli.options import JSON_OUTPUT, NAME, Command, complete_favourite
from discord_profile_studio.core.exceptions import (
    AlreadyRunningError,
    DiscordUnavailableError,
    StudioError,
    ValidationError,
)
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.core.validation import validate_client_id
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.players import PlayerPresence, Status, Track, connect
from discord_profile_studio.rpc import PresenceClient, PresenceSession, background, control
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.rpc.control import Message
from discord_profile_studio.rpc.ipc import is_discord_running
from discord_profile_studio.rpc.source import PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository

app = typer.Typer(
    no_args_is_help=True,
    help="Show a favourite as Rich Presence. The Discord desktop app must be running.",
)

log = get(__name__)

TICK = 1.0  # Short waits so Ctrl+C lands promptly on Windows too
REPLY_TIMEOUT = 10.0
# Longer than a player or Discord may take to answer
ENDING = 6.0

OPTIONAL_NAME = typer.Argument(
    None,
    metavar="NAME",
    help="Name of a saved favourite. Not needed with --list.",
    autocompletion=complete_favourite,
    show_default=False,
)

type Inbox = Queue[tuple[Message, Queue[Message]]]


def _load(name: str) -> Favourite:
    favourite = FavouriteRepository(favourites_file()).get(name)
    problem = validate_client_id(favourite.presence.client_id)

    if problem is not None:
        msg = (
            f"cannot show {name!r}, check its client ID: {problem}; "
            f"set one with: dps fav save {name!r} --client-id ID"
        )
        raise ValidationError(msg)

    return favourite


def _apply(session: PresenceSession, name: str) -> Message:
    try:
        session.apply(_load(name).presence)
    except DiscordUnavailableError as e:
        return {"name": name, "warning": f"{e}; it shows once Discord is running"}
    except StudioError as e:
        return {"error": str(e)}

    return {"name": name}


def _report(reply: Message) -> None:
    if "error" in reply:
        fail(reply["error"])

    if "warning" in reply:
        warning(reply["warning"])
    else:
        success(f"Showing {reply['name']!r}")


def _relay(inbox: Inbox, message: Message) -> Message:
    reply: Queue[Message] = Queue(maxsize=1)
    inbox.put((message, reply))

    try:
        return reply.get(timeout=REPLY_TIMEOUT)
    except Empty:
        return {"error": "the running presence did not answer"}


def _hold(session: PresenceSession, inbox: Inbox, name: str) -> None:
    refreshed = time.monotonic()

    while True:
        try:
            message, reply = inbox.get(timeout=TICK)
        except Empty:
            if time.monotonic() - refreshed >= session.interval:
                refreshed = time.monotonic()

                try:
                    session.refresh()
                except StudioError as e:
                    log.warning("%s", e)

            continue

        match message.get("cmd"):
            case "apply":
                answer = _apply(session, str(message.get("name")))
                name = answer.get("name", name)
                background.remember(name)
                reply.put(answer)
            case "status":
                reply.put({"name": name, "connected": session.client.connected})
            case "clear":
                background.remember(None)
                reply.put({"name": name})
                return
            case other:
                reply.put({"error": f"unknown command {other!r}"})


@app.command(
    cls=Command,
    help=(
        "Show a favourite as the presence in this terminal.\n\n"
        "It stays until Ctrl+C or dps presence clear."
    ),
)
def run(name: str = NAME) -> None:
    inbox: Inbox = Queue()
    session = PresenceSession(PresenceClient(""))

    try:
        listener = control.listen(lambda message: _relay(inbox, message))
    except AlreadyRunningError:
        fail(f"a presence is already running, switch it with: dps presence apply {name}")
    except OSError as e:
        fail(f"could not listen for other dps commands: {e}")

    try:
        _report(_apply(session, name))
        background.remember(name)
        console.print("Press Ctrl+C to stop")
        _hold(session, inbox, name)
    except KeyboardInterrupt:
        background.remember(None)
    finally:
        listener.close()
        session.stop()


@app.command(
    cls=Command,
    help=(
        "Show a favourite as the presence in the background. "
        "A presence that already runs switches to it."
    ),
)
def apply(name: str = NAME) -> None:
    def start(favourite: str) -> subprocess.Popen[Any]:
        _load(favourite)
        return background.spawn(favourite)

    try:
        shown = BackgroundPresence(start=start).show(name)
    except StudioError as e:
        fail(str(e))

    if shown.started:
        success(f"Showing {name!r} in the background, stop it with: dps presence clear")

        if shown.warning:
            warning(shown.warning)
    else:
        _report(
            {"name": shown.name, "warning": shown.warning}
            if shown.warning
            else {"name": shown.name}
        )


@app.command(
    cls=Command,
    help="Show presences that a program writes to stdin.\n\n"
    "One JSON request a line, one JSON reply a line. The presence ends with the input.",
)
def pipe() -> None:
    with closing(PresenceSource(FavouriteRepository(favourites_file()))) as source:
        # Bytes, so the text is UTF-8 on Windows too
        for text in sys.stdin.buffer:
            if text.strip():
                typer.echo(json.dumps(source.answer_text(text)))


def _title(track: Track) -> str:
    title = repr(track.title or track.player)
    return f"{title} by {track.artist}" if track.artist else title


def _list_players() -> None:
    try:
        with closing(connect()) as opened:
            tracks = opened.tracks()
    except StudioError as e:
        fail(str(e))

    if not tracks:
        console.print("Nothing plays")

    for track in tracks.values():
        line(f"{track.player}: {_title(track)}{'' if track.playing else ', paused'}")


def _describe(status: Status) -> str:
    if status.track is None:
        return "Nothing plays"

    shown = "Showing" if status.shown else "Waiting for Discord to show"
    return f"{shown} {_title(status.track)}, from {status.track.player}"


# Says each change once, until the presence ends
def _follow(presence: PlayerPresence) -> None:
    said = ""

    while (status := presence.status).running:
        text = status.problem or _describe(status)

        if text != said:
            said = text
            (warning if status.problem else line)(text)

        time.sleep(TICK)

    fail(status.problem)


@app.command(
    cls=Command,
    help="Show what a desktop player plays, with the look of a favourite.\n\n"
    "Title, artist, cover and time come from the player. It stays until Ctrl+C.",
)
def players(
    name: str | None = OPTIONAL_NAME,
    show_list: bool = typer.Option(
        False, "--list", help="Print what the players have open now, without Discord."
    ),
) -> None:
    if show_list:
        _list_players()
        return

    if name is None:
        msg = "name a saved favourite, or use --list"
        raise typer.BadParameter(msg, param_hint="'NAME'")

    try:
        _load(name)
    except StudioError as e:
        fail(str(e))

    presence = PlayerPresence(FavouriteRepository(favourites_file()), name)
    presence.start()

    try:
        console.print("Press Ctrl+C to stop")
        _follow(presence)
    except KeyboardInterrupt:
        pass
    finally:
        presence.stop(wait=ENDING)


@app.command(cls=Command, help="Stop the running presence and clear it from the profile.")
def clear() -> None:
    reply = control.ask({"cmd": "clear"})

    if reply is None:
        console.print("No presence is running")
        return

    if "error" in reply:
        fail(reply["error"])

    success(f"Cleared {reply['name']!r}")


@app.command(cls=Command, help="Show which favourite the presence shows and if Discord has it.")
def status(as_json: bool = JSON_OUTPUT) -> None:
    reply = control.ask({"cmd": "status"})

    if reply is not None and "error" in reply:
        fail(reply["error"])

    if as_json:
        print_json(
            {
                "running": reply is not None,
                "name": None if reply is None else reply["name"],
                "connected": None if reply is None else bool(reply["connected"]),
                "discord_running": is_discord_running(),
            }
        )
        return

    if reply is None:
        discord = "running" if is_discord_running() else "not running"
        console.print(f"No presence is running, Discord is {discord}")
        return

    link = "connected to Discord" if reply["connected"] else "waiting for Discord"
    console.print(f"Showing {escape(repr(reply['name']))}, {link}")
