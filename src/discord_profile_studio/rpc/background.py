import subprocess
import time
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from discord_profile_studio.core import activity
from discord_profile_studio.core.exceptions import RpcError
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import last_presence_file, write_private
from discord_profile_studio.rpc import control
from discord_profile_studio.rpc.control import Message
from discord_profile_studio.system.launcher import program_command, start

# Seconds a new runner must stay up to count as started
STARTUP = 2.0
RETRY = 0.05
WAITING = "Discord is not running; the presence shows once Discord is running"

log = get(__name__)

type Ask = Callable[[Message], Message | None]
type Spawn = Callable[[str], subprocess.Popen[Any]]


# The runner keeps the names for the next start of the studio, and none once it is told to stop.
# After a crash, a logout or a power cut they are still there
def remember(names: Iterable[str]) -> None:
    path = last_presence_file()

    try:
        if text := "\n".join(names):
            write_private(path, text)
        else:
            path.unlink(missing_ok=True)
    except OSError as e:
        log.warning("could not keep the names of the presences: %s", e)


def last() -> list[str]:
    try:
        text = last_presence_file().read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        log.warning("could not read the names of the last presences: %s", e)
        return []

    return [name for name in text.split("\n") if name]


def spawn(name: str) -> subprocess.Popen[Any]:
    # "--" so a name that starts with a dash is not read as an option
    return start([*program_command(), "presence", "run", "--", name])


@dataclass(frozen=True, slots=True)
class Status:
    names: tuple[str, ...]
    connected: bool


@dataclass(frozen=True, slots=True)
class Shown:
    name: str
    # Set when Discord is not running yet, the runner shows it once Discord starts
    warning: str = ""
    started: bool = False
    # Those whose place it took, because Discord shows only one of them
    replaced: tuple[str, ...] = ()


# The detached `dps presence run` process, seen from another process
class BackgroundPresence:
    def __init__(
        self,
        ask: Ask = control.ask,
        start: Spawn = spawn,
        startup: float = STARTUP,
    ) -> None:
        self.ask: Ask = ask
        self.start: Spawn = start
        self.startup: float = startup
        self.children: list[subprocess.Popen[Any]] = []

    def status(self) -> Status | None:
        self.reap()
        reply = self.ask({"cmd": "status"})

        if reply is None:
            return None

        if "error" in reply:
            raise RpcError(str(reply["error"]))

        return Status(tuple(reply.get("names", ())), bool(reply.get("connected")))

    # Adds the favourite to the running presences, or starts the first one in the background
    def show(self, name: str) -> Shown:
        with activity.record("IPC", f"SET_ACTIVITY {name}") as call:
            shown = self._show(name)
            call.result = "waiting" if shown.warning else "sent"

        return shown

    def _show(self, name: str) -> Shown:
        reply = self.ask({"cmd": "apply", "name": name})

        if reply is not None:
            return self._answered(reply, name)

        child = self.start(name)
        status = self._started(child, name)

        if child.poll() is None:
            self.children.append(child)
            waiting = status is not None and status.get("connected") is False
            return Shown(name, WAITING if waiting else "", started=True)

        # Another caller may have won the startup race while our child exited on the lock
        reply = self._handoff(name)

        if reply is not None:
            return self._answered(reply, name)

        msg = f"the presence stopped right away, see why with: dps presence run {name!r}"
        raise RpcError(msg)

    @staticmethod
    def _answered(reply: Message, name: str) -> Shown:
        if "error" in reply:
            raise RpcError(str(reply["error"]))

        return Shown(
            str(reply.get("name", name)),
            str(reply.get("warning", "")),
            replaced=tuple(reply.get("replaced", ())),
        )

    # Its first answer comes once the presence is shown or waits for Discord, None when it ended
    def _started(self, child: subprocess.Popen[Any], name: str) -> Message | None:
        deadline = time.monotonic() + self.startup

        while True:
            with suppress(subprocess.TimeoutExpired):
                child.wait(timeout=RETRY)
                return None

            status = self.ask({"cmd": "status"})
            answered = status is not None and name in status.get("names", ())

            if answered or time.monotonic() >= deadline:
                return status

    def _handoff(self, name: str) -> Message | None:
        deadline = time.monotonic() + self.startup

        while True:
            reply = self.ask({"cmd": "apply", "name": name})

            if reply is not None or not control.running() or time.monotonic() >= deadline:
                return reply

            time.sleep(RETRY)

    # Ends one, or all without a name. Returns the names of those that ended
    def stop(self, name: str | None = None) -> list[str]:
        with activity.record("IPC", "clear activity") as call:
            reply = self.ask({"cmd": "clear", "name": name})
            self.reap()

            if reply is None:
                call.result = "not running"
                return []

            if "error" in reply:
                raise RpcError(str(reply["error"]))

            call.result = "sent"

        return list(reply.get("names", ()))

    # A runner that ended stays a zombie until its parent waits for it
    def reap(self) -> None:
        self.children = [child for child in self.children if child.poll() is None]
