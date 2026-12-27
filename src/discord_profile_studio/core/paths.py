import hashlib
import os
import sys
import tempfile
import warnings
from pathlib import Path

from platformdirs import (
    user_cache_path,
    user_config_path,
    user_data_path,
    user_log_path,
    user_runtime_path,
)

APP_NAME = "discord-profile-studio"
DIR_MODE = 0o700
FILE_MODE = 0o600


# A portable archive has this folder beside its programs, and all that they keep stays in it
def portable_dir() -> Path | None:
    folder = Path(sys.executable).parent / "data"

    return folder if getattr(sys, "frozen", False) and folder.is_dir() else None


def config_dir() -> Path:
    return portable_dir() or user_config_path(APP_NAME, appauthor=False)


def data_dir() -> Path:
    return portable_dir() or user_data_path(APP_NAME, appauthor=False)


def cache_dir() -> Path:
    portable = portable_dir()

    return portable / "cache" if portable else user_cache_path(APP_NAME, appauthor=False)


# Locks and sockets. They stay on the computer, because the path of a socket has to be short. A
# portable studio has its own, or it would only bring the installed one to the front
def runtime_dir() -> Path:
    portable = portable_dir()
    name = APP_NAME

    if portable:
        name += "-" + hashlib.sha256(str(portable.resolve()).encode()).hexdigest()[:8]

    # platformdirs warns where XDG_RUNTIME_DIR is not set, its answer is right all the same
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return user_runtime_path(name, appauthor=False)


def settings_file() -> Path:
    return config_dir() / "settings.json"


def window_file() -> Path:
    return config_dir() / "window.json"


def favourites_file() -> Path:
    return data_dir() / "favourites.json"


# The unsaved edits of the window
def draft_file() -> Path:
    return data_dir() / "draft.json"


# The name of the favourite that was shown last, gone once the presence is stopped
def last_presence_file() -> Path:
    return data_dir() / "last-presence"


def pictures_dir() -> Path:
    return data_dir() / "pictures"


def token_file() -> Path:
    return data_dir() / "tokens.enc"


def lock_file() -> Path:
    return runtime_dir() / "dps.lock"


def log_file() -> Path:
    return (portable_dir() or user_log_path(APP_NAME, appauthor=False)) / "dps.log"


def restrict(path: Path, mode: int) -> None:
    if sys.platform == "win32":
        return

    path.chmod(mode)


def ensure_private(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    restrict(path.parent, DIR_MODE)  # Owner only

    if path.exists():
        restrict(path, FILE_MODE)

    return path


# Unique temp file (owner only on POSIX), so the target is never half written or shared
def write_atomic(path: Path, data: str | bytes) -> None:
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    temporary = Path(name)

    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data.encode() if isinstance(data, str) else data)
            file.flush()
            # On the disk before the rename, or a power cut could leave an empty file
            os.fsync(file.fileno())

        # Replace og file with the temporary one
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def write_private(path: Path, data: str | bytes) -> Path:
    ensure_private(path)  # Make sure it has correct perms + exists
    write_atomic(path, data)
    restrict(path, FILE_MODE)

    return path
