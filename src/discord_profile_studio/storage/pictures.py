# Copies of the pictures of profiles, so a profile stays whole when the original goes
import hashlib
from pathlib import Path

from PIL import Image

from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.paths import pictures_dir, write_private

# What Discord takes as an avatar or a banner, with the ending of the copy
ENDINGS = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
MAX_BYTES = 32 * 1024 * 1024


# The name of the copy, the same for the same picture
def keep(source: Path) -> str:
    try:
        if source.stat().st_size > MAX_BYTES:
            msg = f"{source.name} is larger than {MAX_BYTES // 1024**2} MB"
            raise StorageError(msg)

        data = source.read_bytes()

        with Image.open(source, formats=tuple(ENDINGS)) as image:
            ending = ENDINGS[str(image.format)]
    except (OSError, Image.DecompressionBombError) as e:
        msg = f"{source.name} is not a PNG, JPEG, GIF or WebP picture that can be read"
        raise StorageError(msg) from e

    name = hashlib.sha256(data).hexdigest()[:32] + ending
    write_private(pictures_dir() / name, data)
    return name


# None for a copy that is not there. A name from an imported file never leads out of the folder
def find(name: str) -> Path | None:
    path = pictures_dir() / name
    return path if name and Path(name).name == name and path.is_file() else None
