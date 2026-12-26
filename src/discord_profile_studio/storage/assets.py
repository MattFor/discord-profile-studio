import hashlib
import shutil
import threading
import time
from contextlib import suppress
from pathlib import Path

import httpx

from discord_profile_studio.core import activity
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.paths import write_private

# Per read, so DEADLINE bounds the whole download
TIMEOUT = 15.0
DEADLINE = 60.0
MAX_BYTES = 8 * 1024 * 1024
# Past this the least recently used files go, newest last
MAX_CACHE = 64 * 1024 * 1024
# A temporary file this old belongs to a download that died, not to one still running
STALE_S = 10 * 60.0
# Downloads of one URL wait for each other, so two sizes of one image fetch it once
LOCKS = 64


class AssetCache:
    def __init__(self, root: Path) -> None:
        self.root: Path = root
        self._locks: list[threading.Lock] = [threading.Lock() for _ in range(LOCKS)]

    def path_for(self, key: str) -> Path:
        return self.root / hashlib.sha256(key.encode()).hexdigest()

    def fetch(self, url: str) -> Path:
        path = self.path_for(url)

        with self._locks[int(path.name[:8], 16) % LOCKS]:
            if path.exists():
                # Marks it recently used for the sweep; Windows refuses while another load reads it
                with suppress(OSError):
                    path.touch()

                return path

            self._download(url, path)

        self.sweep(MAX_CACHE)

        return path

    # Least recently used files go first until the rest fit in limit bytes
    def sweep(self, limit: int = MAX_CACHE) -> None:
        now = time.time()
        files: list[tuple[float, int, Path]] = []

        for entry in self._entries():
            try:
                stat = entry.stat()
            except OSError:
                continue

            if entry.suffix != ".tmp":
                files.append((stat.st_mtime, stat.st_size, entry))
            elif now - stat.st_mtime > STALE_S:
                entry.unlink(missing_ok=True)

        total = sum(size for _, size, _ in files)

        for _, size, entry in sorted(files):
            if total <= limit:
                break

            # Windows refuses while a load reads it, it goes on a later sweep
            with suppress(OSError):
                entry.unlink(missing_ok=True)
                total -= size

    def clear(self) -> None:
        with suppress(FileNotFoundError):
            shutil.rmtree(self.root)

    def _entries(self) -> list[Path]:
        try:
            return list(self.root.iterdir())
        except OSError:
            return []

    def _download(self, url: str, path: Path) -> None:
        if not url.startswith(("https://", "http://")):
            msg = f"not an http(s) URL: {url}"
            raise StorageError(msg)

        data = bytearray()
        deadline = time.monotonic() + DEADLINE

        try:
            with (
                activity.record("GET", url) as call,
                httpx.stream(
                    "GET",
                    url,
                    headers={"Accept-Encoding": "identity"},
                    timeout=TIMEOUT,
                    follow_redirects=True,
                ) as response,
            ):
                call.result = str(response.status_code)
                response.raise_for_status()
                encoding = response.headers.get("Content-Encoding", "identity")

                # Raw bytes are counted, so a compressed body can never inflate past the cap
                if encoding.lower() != "identity":
                    msg = f"{url} came {encoding}-compressed"
                    raise StorageError(msg)

                for chunk in response.iter_raw():
                    data += chunk

                    if len(data) > MAX_BYTES:
                        msg = f"{url} is larger than {MAX_BYTES // 1024 // 1024} MiB"
                        raise StorageError(msg)

                    if time.monotonic() >= deadline:
                        msg = f"{url} took longer than {DEADLINE:.0f} s to download"
                        raise StorageError(msg)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            msg = f"could not download {url}: {e}"
            raise StorageError(msg) from e

        try:
            # Written to a temporary file first, so a crash never leaves a half file cached
            write_private(path, bytes(data))
        except OSError as e:
            msg = f"could not cache {url}: {e}"
            raise StorageError(msg) from e
