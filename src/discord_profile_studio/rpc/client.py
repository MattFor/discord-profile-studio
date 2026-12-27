import json
import os
import struct
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING, Any, cast

from discord_profile_studio.core.exceptions import (
    DiscordBusyError,
    DiscordUnavailableError,
    RpcError,
)
from discord_profile_studio.rpc.ipc import answered, discover

if TYPE_CHECKING:
    from io import RawIOBase

HANDSHAKE, FRAME, CLOSE = 0, 1, 2
HEADER = struct.Struct("<II")
# Seconds that a new connection may take before the caller goes on without it
PROMPT = 2.0


class PresenceClient:
    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self.connected = False
        self.connected_at = 0
        self._pipe: RawIOBase | None = None
        # Discord has the handshake, but has not answered it
        self._queued = False

    # Discord takes two connections of an application at once and one more every 30 seconds, as
    # measured in December 2026. The others wait in line, and a new try would go to its end. So the
    # connection stays open, and the next call looks for the answer again
    def connect(self) -> None:
        wait = 0.0 if self._queued else PROMPT

        try:
            if not self._queued:
                self.close()
                self._pipe = discover()
                self._send(HANDSHAKE, {"v": 1, "client_id": self.client_id})

            self._queued = not self._answered(wait)

            if not self._queued:
                self._receive()
        except BaseException:
            self.close()
            raise

        if self._queued:
            msg = "Discord has not answered yet, an application can connect about twice a minute"
            raise DiscordBusyError(msg)

        self.connected = True
        self.connected_at = int(time.time())

    def update(self, activity: dict[str, Any]) -> None:
        args = {"pid": os.getpid(), "activity": activity}
        self._send(FRAME, {"cmd": "SET_ACTIVITY", "args": args, "nonce": str(uuid.uuid4())})
        reply = self._receive()

        if reply.get("evt") == "ERROR":
            msg = f"Discord rejected the presence: {reply.get('data', {}).get('message')}"
            raise RpcError(msg)

    def close(self) -> None:
        pipe, self._pipe = self._pipe, None
        self.connected = self._queued = False

        if pipe is not None:
            with suppress(OSError):
                pipe.close()

    def _send(self, op: int, data: dict[str, Any]) -> None:
        if self._pipe is None:
            msg = "Not connected to Discord"
            raise DiscordUnavailableError(msg)

        body = json.dumps(data).encode()

        with self._closing():
            self._write(HEADER.pack(op, len(body)) + body)

    def _answered(self, seconds: float) -> bool:
        with self._closing():
            return answered(cast("RawIOBase", self._pipe), seconds)

    def _receive(self) -> dict[str, Any]:
        with self._closing():
            op, length = HEADER.unpack(self._read(HEADER.size))
            reply = cast("dict[str, Any]", json.loads(self._read(length)))

        if op == CLOSE:
            self.close()
            msg = f"Discord closed the connection: {reply.get('message', reply)}"
            raise RpcError(msg)

        return reply

    @contextmanager
    def _closing(self) -> Generator[None]:
        try:
            yield
        except (OSError, ValueError) as e:
            self.close()
            msg = f"Lost the connection to Discord: {e}"
            raise DiscordUnavailableError(msg) from e

    def _write(self, data: bytes) -> None:
        view = memoryview(data)

        while view:
            view = view[cast("RawIOBase", self._pipe).write(view) or 0 :]

    def _read(self, size: int) -> bytes:
        data = b""

        while len(data) < size:
            chunk = cast("RawIOBase", self._pipe).read(size - len(data))

            if not chunk:
                msg = "Discord closed the connection"
                raise ConnectionResetError(msg)

            data += chunk

        return data
