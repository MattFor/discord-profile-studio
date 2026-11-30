import getpass
import json
import secrets
import sys
from collections.abc import Callable
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener
from pathlib import Path
from threading import Thread
from typing import Any, cast

from discord_profile_studio.core.paths import ensure_private, runtime_dir, write_private

type Message = dict[str, Any]


def address() -> str:
    if sys.platform == "win32":
        return rf"\\.\pipe\discord-profile-studio-{getpass.getuser()}"

    return str(runtime_dir() / "presence.sock")


def key_file() -> Path:
    return runtime_dir() / "presence.key"


# None when no presence is running
def ask(message: Message) -> Message | None:
    try:
        with Client(address(), authkey=key_file().read_bytes()) as connection:
            connection.send_bytes(json.dumps(message).encode())
            return cast("Message", json.loads(connection.recv_bytes()))
    except (OSError, EOFError, ValueError, AuthenticationError):
        return None


def _serve(listener: Listener, handle: Callable[[Message], Message]) -> None:
    while True:
        try:
            connection = listener.accept()
        except AuthenticationError:
            continue
        except OSError:
            return  # Listener closed

        with connection:
            try:
                request = cast("Message", json.loads(connection.recv_bytes()))
                connection.send_bytes(json.dumps(handle(request)).encode())
            except (OSError, EOFError, ValueError):
                continue


# Callers check ask() first, a socket left behind by a crash is removed here
def listen(handle: Callable[[Message], Message]) -> Listener:
    key = secrets.token_bytes(32)
    write_private(key_file(), key)

    if sys.platform != "win32":
        ensure_private(Path(address())).unlink(missing_ok=True)

    listener = Listener(address(), authkey=key)
    Thread(target=_serve, args=(listener, handle), daemon=True, name="dps-control").start()
    return listener
