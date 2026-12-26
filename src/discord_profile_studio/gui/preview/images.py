import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk
from PIL.Image import Transpose

from discord_profile_studio.core.exceptions import RpcError
from discord_profile_studio.rpc import assets as rpc_assets
from discord_profile_studio.storage.assets import DEADLINE, TIMEOUT, AssetCache

POLL_MS = 50
# Quiet time before wanted images load, so a URL being typed is fetched only where typing stops
DEBOUNCE_MS = 500
# Checked from the header, before any pixels are decoded
MAX_PIXELS = 4096 * 4096
# Corners are drawn this many times larger and scaled down, so they come out smooth
SMOOTH = 4
# Decoded images kept, so hovering another favourite and back needs no reload
KEEP = 32
# What Discord serves; Pillow would otherwise hand EPS to Ghostscript, which has no timeout
FORMATS = ("PNG", "JPEG", "GIF", "WEBP")
# A failed image is tried again once it is wanted after this long, the network may be back
RETRY_S = 60.0
# A load still running after the limits of the name lookup and the download is given up,
# a DNS lookup has no timeout
GIVE_UP_S = rpc_assets.TIMEOUT + DEADLINE + TIMEOUT + 5
# Images downloaded and decoded at once, so a favourite full of large ones cannot pile up memory
# and a lookup that hangs holds one worker, not a growing number of threads
WORKERS = 4

# In place of a radius: the large picture of a widget, which fades out to the left
FADED = -1
FADE = 28
# And the banner of a profile, which is round at the top like its card
TOP = -2
TOP_RADIUS = 8

# A URL, a file, or the client id of an application and the name of its art asset
Source = str | Path | tuple[str, str]
# The side of a square, or a width and a height
Size = int | tuple[int, int]
# Source, size, radius
Name = tuple[Source, Size, int]


class ImageStore:
    def __init__(self, cache_dir: Path, owner: tk.Misc, on_change: Callable[[], None]) -> None:
        self.cache: AssetCache = AssetCache(cache_dir / "assets")
        self.owner: tk.Misc = owner
        # Called on the Tk thread whenever an image loaded or failed, so the card can redraw
        self.on_change: Callable[[], None] = on_change
        # Tk drops an image as soon as Python lets go of it
        self.images: dict[Name, ImageTk.PhotoImage] = {}
        # What the current draw asked for, the panel clears it before each draw
        self.wanted: set[Name] = set()
        # When each running load started, and when each failed one failed
        self.pending: dict[Name, float] = {}
        self.failed: dict[Name, float] = {}
        self.results: queue.Queue[tuple[Name, Image.Image | Exception]] = queue.Queue()
        self.timer: str | None = None
        self.poller: str | None = None
        self.closed: bool = False
        # Loads waiting for a worker; workers start as loads come and end once none are left
        self.jobs: queue.Queue[Name] = queue.Queue()
        self.workers: int = 0
        self.lock: threading.Lock = threading.Lock()

    # None until the image is downloaded and decoded, and while it has failed.
    # The key is a URL, a file or the name of an art asset; a radius equal to the size gives a
    # circle
    def rounded(
        self, key: str | Path, size: Size, radius: int, client_id: str = ""
    ) -> ImageTk.PhotoImage | None:
        name = _name(key, size, radius, client_id)
        self.wanted.add(name)

        if name in self.images:
            self.images[name] = self.images.pop(name)  # Most recently used last
            return self.images[name]

        if name not in self.pending and not self._failed_lately(name):
            self._debounce()

        return None

    def has_failed(self, key: str, size: Size, radius: int, client_id: str = "") -> bool:
        return self._failed_lately(_name(key, size, radius, client_id))

    # An image uploaded since may exist by now, a broken URL stays failed until RETRY_S
    def retry_names(self) -> None:
        self.failed = {name: at for name, at in self.failed.items() if isinstance(name[0], str)}

    # Drops the least recently used images past KEEP, so typed-over variants don't pile up
    def prune(self) -> None:
        unused = [name for name in self.images if name not in self.wanted]

        for name in unused[: max(0, len(self.images) - KEEP)]:
            del self.images[name]

    # On the Tk thread when the owner goes, so no timer fires into a destroyed widget
    def close(self) -> None:
        self.closed = True

        for timer in (self.timer, self.poller):
            if timer is not None:
                self.owner.after_cancel(timer)

        self.timer = self.poller = None
        self.pending.clear()

        # Workers end after the load they are on, a hung lookup keeps only its own
        with self.lock:
            while not self.jobs.empty():
                self.jobs.get_nowait()

        # Freed here, a garbage collection on a worker thread must never free Tk images
        self.images.clear()

    def _failed_lately(self, name: Name) -> bool:
        failed = self.failed.get(name)

        return failed is not None and time.monotonic() - failed < RETRY_S

    def _debounce(self) -> None:
        if self.closed:
            return

        if self.timer is not None:
            self.owner.after_cancel(self.timer)

        self.timer = self.owner.after(DEBOUNCE_MS, self._load_wanted)

    def _load_wanted(self) -> None:
        self.timer = None

        for name in self.wanted - self.images.keys() - self.pending.keys():
            if not self._failed_lately(name):
                self._load(name)

    # Download and decode run off the Tk thread, one after() loop collects every result
    def _load(self, name: Name) -> None:
        self.pending[name] = time.monotonic()
        self.jobs.put(name)

        with self.lock:
            start = self.workers < WORKERS

            if start:
                self.workers += 1

        if start:
            threading.Thread(target=self._work, daemon=True, name="dps-images").start()

        if self.poller is None:
            self.poller = self.owner.after(POLL_MS, self._poll)

    def _work(self) -> None:
        while (name := self._next()) is not None:
            try:
                result: Image.Image | Exception = _rounded(self.cache, *name)
            except Exception as e:  # Any failure leaves the tile in place
                result = e

            self.results.put((name, result))

    # Taken and counted under one lock, so a load queued as the last worker ends still gets one
    def _next(self) -> Name | None:
        with self.lock:
            while not self.closed:
                try:
                    name = self.jobs.get_nowait()
                except queue.Empty:
                    break

                # A load given up on while it waited is skipped
                if name in self.pending:
                    return name

            self.workers -= 1
            return None

    def _poll(self) -> None:
        self.poller = None
        changed = False

        while True:
            try:
                name, result = self.results.get_nowait()
            except queue.Empty:
                break

            # Late results of loads already given up on are dropped
            if self.pending.pop(name, None) is None:
                continue

            changed = True

            if isinstance(result, Exception):
                self.failed[name] = time.monotonic()
            else:
                self.failed.pop(name, None)
                self.images[name] = ImageTk.PhotoImage(result, master=self.owner)

        now = time.monotonic()

        for name, started in list(self.pending.items()):
            if now - started > GIVE_UP_S:
                del self.pending[name]
                self.failed[name] = now
                changed = True

        if self.pending:
            self.poller = self.owner.after(POLL_MS, self._poll)

        if changed:
            self.on_change()


# A URL is the same image in every application, so typing a client id never reloads it
def _name(key: str | Path, size: Size, radius: int, client_id: str) -> Name:
    if isinstance(key, Path) or not client_id or key.startswith(("https://", "http://")):
        return (key, size, radius)

    return ((client_id, key), size, radius)


def _rounded(cache: AssetCache, source: Source, size: Size, radius: int) -> Image.Image:
    box = (size, size) if isinstance(size, int) else size

    if isinstance(source, Path):
        return _shaped(_open(source, box), box, radius)

    client_id, key = ("", source) if isinstance(source, str) else source
    url = rpc_assets.icon_url(client_id, key)

    if url is None:
        msg = f"application {client_id or '(none)'} has no art asset named {key!r}"
        raise RpcError(msg)

    path = cache.fetch(url)

    try:
        image = _open(path, box)
    except Exception:  # Pillow raises many error types on broken files
        # Dropped so the next try downloads it again; Windows refuses while another load reads it
        with suppress(OSError):
            path.unlink(missing_ok=True)

        raise

    return _shaped(image, box, radius)


# Discord keeps the top of a faded picture, and the middle of any other
def _shaped(image: Image.Image, box: tuple[int, int], radius: int) -> Image.Image:
    image = ImageOps.fit(image, box, centering=(0.5, 0.0 if radius == FADED else 0.5))
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask(box, radius)))

    return image


def mask(box: tuple[int, int], radius: int) -> Image.Image:
    if radius == FADED:
        return fade(box)

    if radius == TOP:
        # The lower corners lie outside
        return _corners((box[0], box[1] + TOP_RADIUS), TOP_RADIUS).crop((0, 0, *box))

    return _corners(box, radius)


def _corners(box: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", (box[0] * SMOOTH, box[1] * SMOOTH))
    corners = (0, 0, mask.width - 1, mask.height - 1)
    ImageDraw.Draw(mask).rounded_rectangle(corners, radius * SMOOTH, fill=255)

    return mask.reduce(SMOOTH)


def fade(box: tuple[int, int]) -> Image.Image:
    mask = Image.new("L", box, 255)
    ramp = Image.linear_gradient("L").transpose(Transpose.ROTATE_90)
    mask.paste(ramp.resize((FADE, box[1])), (0, 0))

    return mask


def _open(path: Path, box: tuple[int, int]) -> Image.Image:
    with Image.open(path, formats=FORMATS) as image:
        if image.width * image.height > MAX_PIXELS:
            msg = f"{image.width}x{image.height} is more than {MAX_PIXELS} pixels"
            raise ValueError(msg)

        # A JPEG decodes straight at a fraction of its size when that still covers the tile
        image.draft("RGB", box)

        # Photos carry their rotation in EXIF, browsers and Discord apply it
        return ImageOps.exif_transpose(image).convert("RGBA")
