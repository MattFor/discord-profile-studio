import json
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from threading import Event as Flag
from urllib.parse import urlsplit

import platformdirs
from download_gifs import (
    Event,
    Options,
    Stats,
    download,
    have_ffmpeg,
    is_expired,
    load_entries,
    strip_media_ext,
    video_to_gif,
)
from PIL import Image, ImageSequence

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.paths import data_dir, write_private
from discord_profile_studio.storage.assets import AssetCache

# A GIF of a minute has more, and holds a gigabyte once decoded
MAX_FRAMES = 300
MAX_PIXELS = 4096 * 4096
FORMATS = ("PNG", "JPEG", "GIF", "WEBP")
# Many GIFs name no time or 0 for a frame, browsers take this one then
FRAME_MS = 100
MIN_FRAME_MS = 20
FPS = 15
MOVING = (".gif", ".webp")
# Tenor serves each video as a GIF too, the end of its ID names the size
TENOR = re.compile(r"media\.tenor\.com?/([\w-]+)AAAP\w/([^/?]+)\.(?:mp4|webm)")
SMALL, LARGE = "AAAAM", "AAAAd"


@dataclass(frozen=True, slots=True)
class Gif:
    # The link that was sent in a chat
    page: str
    source: str
    # Of its file, begins with the place in the list of Discord
    stem: str

    @property
    def order(self) -> int:
        return int(self.stem.partition("_")[0])

    @property
    def name(self) -> str:
        words = re.sub(r"[-_]+", " ", self.stem.partition("_")[2])
        return re.sub(r"( gif)?( \d+)?$", "", words) or words

    @property
    def expired(self) -> bool:
        return is_expired(self.source)


def _library() -> Path:
    return data_dir() / "favourite-gifs.json"


def _read(path: Path) -> list[Gif]:
    try:
        return [Gif(*entry) for entry in load_entries(path)]
    except (OSError, ValueError) as e:
        msg = tr(
            "the file {name} is not a list of favourite GIFs: {problem}", name=path.name, problem=e
        )
        raise StorageError(msg) from e


# The newest first, as in Discord
def load() -> list[Gif]:
    path = _library()
    return sorted(_read(path), key=lambda gif: gif.order, reverse=True) if path.exists() else []


# Takes the place of the list from before
def keep(path: Path) -> list[Gif]:
    if not _read(path):
        msg = tr("the file {name} holds no GIFs", name=path.name)
        raise StorageError(msg)

    try:
        write_private(_library(), path.read_text(encoding="utf-8"))
    except OSError as e:
        msg = f"cannot keep the list of the GIFs: {e}"
        raise StorageError(msg) from e

    return load()


def folder() -> Path:
    chosen = config.load().gif_folder
    return Path(chosen) if chosen else Path(platformdirs.user_pictures_dir()) / "discord-gifs"


# The file of each GIF that is saved, by its stem
def saved(where: Path) -> dict[str, Path]:
    try:
        return {strip_media_ext(path.name): path for path in where.iterdir() if path.is_file()}
    except OSError:
        return {}


# The address of a picture, None when only a video is there
def picture(gif: Gif, *, large: bool) -> str | None:
    if found := TENOR.search(gif.source):
        return f"https://media.tenor.com/{found[1]}{LARGE if large else SMALL}/{found[2]}.gif"

    parts = urlsplit(gif.source)

    # Discord draws the first frame of anything that it passes on
    if not large and (parts.hostname or "").endswith(".discordapp.net"):
        return f"{gif.source}{'&' if parts.query else '?'}format=webp&width=300&height=300"

    for address in (gif.source, gif.page):
        if urlsplit(address).path.lower().endswith(MOVING):
            return address

    return None


# A file that Pillow can play. A video becomes a GIF, which needs ffmpeg
def playable(gif: Gif, file: Path | None, cache: AssetCache, width: int) -> Path:
    address = None if file else picture(gif, large=True)

    if address is not None:
        return cache.fetch(address)

    video = file or cache.fetch(gif.source)

    if file is not None and file.suffix.lower() in MOVING:
        return file

    made = cache.path_for(f"{gif.source} {width}")

    if not made.exists():
        if not have_ffmpeg():
            raise StorageError(tr("this one is a video, which needs ffmpeg to play here"))

        video_to_gif(video, made, FPS, width)

    return made


# Each picture and how many milliseconds it stays
def frames(
    path: Path, shape: Callable[[Image.Image], Image.Image], most: int = MAX_FRAMES
) -> Iterator[tuple[Image.Image, int]]:
    with Image.open(path, formats=FORMATS) as image:
        if image.width * image.height > MAX_PIXELS:
            msg = f"{image.width}x{image.height} is more than {MAX_PIXELS} pixels"
            raise StorageError(msg)

        for frame in islice(ImageSequence.Iterator(image), most):
            stays = int(frame.info.get("duration") or FRAME_MS)
            yield shape(frame.convert("RGBA")), max(stays, MIN_FRAME_MS)


# on_event comes from a worker thread. No new one starts once stop is set
def save(gifs: Sequence[Gif], where: Path, on_event: Callable[[Event], None], stop: Flag) -> Stats:
    listed = {gif.page: {"src": gif.source, "order": gif.order} for gif in gifs}

    with tempfile.TemporaryDirectory() as folder_:
        path = Path(folder_) / "list.json"
        path.write_text(json.dumps(listed), encoding="utf-8")

        try:
            return download(path, where, Options(normalize=False), on_event, stop)
        except (OSError, ValueError) as e:
            msg = f"cannot save the GIFs in {where}: {e}"
            raise StorageError(msg) from e
