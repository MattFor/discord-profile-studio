import contextlib
import os
import sys
import time
from collections.abc import Generator
from pathlib import Path

from discord_profile_studio.core.paths import FILE_MODE, ensure_private

RETRY = 0.02


# None when somebody else holds it; the OS drops it when the process dies
def acquire(path: Path) -> int | None:
    fd = os.open(ensure_private(path), os.O_RDWR | os.O_CREAT, FILE_MODE)

    try:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None

    return fd


def release(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt  # noqa: PLC0415

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    os.close(fd)


# Raises TimeoutError, an OSError like the others that opening the lock file can raise
@contextlib.contextmanager
def locked(path: Path, timeout: float) -> Generator[None]:
    deadline = time.monotonic() + timeout

    while (fd := acquire(path)) is None:
        if time.monotonic() > deadline:
            msg = "another program is using it"
            raise TimeoutError(msg)

        time.sleep(RETRY)

    try:
        yield
    finally:
        release(fd)
