import json
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.paths import write_private
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.storage.document import from_text, to_text


# The unsaved favourite and the stored content its edits started from
def write(path: Path, current: Favourite, loaded: Favourite) -> None:
    # A new favourite has no name yet, and one file cannot hold the same name twice
    both = [replace(current, name="current"), replace(loaded, name="loaded")]
    document = {"name": current.name, "versions": json.loads(to_text(both))}

    try:
        write_private(path, json.dumps(document, ensure_ascii=False) + "\n")
    except OSError as e:
        msg = f"cannot write {path}: {e}"
        raise StorageError(msg) from e


# None without a draft
def read(path: Path) -> tuple[Favourite, Favourite] | None:
    try:
        document = cast("dict[str, Any]", json.loads(path.read_text(encoding="utf-8")))
        name = str(document["name"])
        current, loaded = from_text(json.dumps(document["versions"]))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        msg = f"cannot read {path}: {e}"
        raise StorageError(msg) from e

    return replace(current, name=name), replace(loaded, name=name)
