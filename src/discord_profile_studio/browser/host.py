import json
import struct
import sys
from collections.abc import Iterator
from contextlib import closing
from typing import BinaryIO

from discord_profile_studio.core.logging import get, setup
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.rpc.source import Message, PresenceSource
from discord_profile_studio.storage.repository import FavouriteRepository

LENGTH = struct.Struct("=I")
# A presence is a few kilobytes, anything near this is not from our extension
MAX_MESSAGE = 1 << 20

log = get(__name__)


# Native messaging: a length in the byte order of the machine, then that much JSON
def read(stream: BinaryIO) -> Iterator[object]:
    while len(header := stream.read(LENGTH.size)) == LENGTH.size:
        (length,) = LENGTH.unpack(header)

        if length > MAX_MESSAGE:
            log.error("the browser sent a message of %d bytes, stopping", length)
            return

        body = stream.read(length)

        if len(body) < length:
            return

        try:
            yield json.loads(body)
        except ValueError as e:
            log.error("the browser sent a broken message, stopping: %s", e)  # noqa: TRY400
            return


def write(stream: BinaryIO, message: Message) -> None:
    body = json.dumps(message).encode()
    stream.write(LENGTH.pack(len(body)) + body)
    stream.flush()


# The browser starts this, and closes stdin when the extension disconnects or the browser quits
def main() -> None:
    setup(verbose=0)

    with closing(PresenceSource(FavouriteRepository(favourites_file()))) as source:
        for request in read(sys.stdin.buffer):
            write(sys.stdout.buffer, source.answer(request))
