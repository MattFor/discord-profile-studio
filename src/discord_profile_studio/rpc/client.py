import json
import os
import struct
import time
import uuid
from contextlib import suppress
from typing import TYPE_CHECKING, Any, cast

from discord_profile_studio.core.exceptions import DiscordUnavailableError, RpcError
from discord_profile_studio.rpc.ipc import discover

if TYPE_CHECKING:
    from io import RawIOBase

HANDSHAKE, FRAME, CLOSE = 0, 1, 2
HEADER = struct.Struct("<II")


class PresenceClient:
    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self.connected = False
        self.connected_at = 0
        self._pipe: RawIOBase | None = None

    def connect(self) -> None:
        self.close()
        self._pipe = discover()

        try:
            self._request(HANDSHAKE, {"v": 1, "client_id": self.client_id})
        except BaseException:
            self.close()
            raise

        self.connected = True
        self.connected_at = int(time.time())

    def update(self, activity: dict[str, Any]) -> None:
        args = {"pid": os.getpid(), "activity": activity}
        reply = self._request(
            FRAME, {"cmd": "SET_ACTIVITY", "args": args, "nonce": str(uuid.uuid4())}
        )

        if reply.get("evt") == "ERROR":
            msg = f"Discord rejected the presence: {reply.get('data', {}).get('message')}"
            raise RpcError(msg)

    def close(self) -> None:
        pipe, self._pipe, self.connected = self._pipe, None, False

        if pipe is not None:
            with suppress(OSError):
                pipe.close()

    def _request(self, op: int, data: dict[str, Any]) -> dict[str, Any]:
        if self._pipe is None:
            msg = "Not connected to Discord"
            raise DiscordUnavailableError(msg)

        body = json.dumps(data).encode()

        try:
            self._write(HEADER.pack(op, len(body)) + body)
            op, length = HEADER.unpack(self._read(HEADER.size))
            reply = cast("dict[str, Any]", json.loads(self._read(length)))
        except (OSError, ValueError) as e:
            self.close()
            msg = f"Lost the connection to Discord: {e}"
            raise DiscordUnavailableError(msg) from e

        if op == CLOSE:
            self.close()
            msg = f"Discord closed the connection: {reply.get('message', reply)}"
            raise RpcError(msg)

        return reply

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
