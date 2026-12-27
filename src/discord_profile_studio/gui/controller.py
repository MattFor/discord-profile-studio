import re
import time
from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from discord_profile_studio.core.exceptions import (
    FavouriteNotFoundError,
    RpcError,
    StorageError,
    StudioError,
    ValidationError,
)
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.validation import validate_client_id
from discord_profile_studio.gui.history import PARTS, Parts, differing, parts
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.importers.customrp import load_all, load_preset, load_settings
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.rpc import background
from discord_profile_studio.rpc.background import BackgroundPresence, Shown, Status
from discord_profile_studio.rpc.switching import Switcher
from discord_profile_studio.storage.document import free_name, from_text, to_text
from discord_profile_studio.storage.repository import FavouriteRepository

_DIGITS = re.compile(r"(\d+)")


class FavouriteConflictError(StorageError):
    def __init__(self, stored: Favourite, parts: Sequence[str]) -> None:
        super().__init__(
            tr(
                "not saved, '{name}' also changed outside this window: {parts}",
                name=stored.name,
                parts=", ".join(PARTS[part] for part in parts),
            )
        )
        self.stored: Favourite = stored
        self.parts: Sequence[str] = parts


@dataclass(frozen=True, slots=True)
class Deleted:
    favourite: Favourite
    # It was open, with these edits not saved
    edits: Parts | None
    moment: float


def _utc_now() -> datetime:
    return datetime.now(UTC)


# Case-insensitive, with numbers in number order: "Fav 2" sorts before "Fav 10"
def sort_key(name: str) -> tuple[tuple[str | int, ...], str]:
    parts = _DIGITS.split(name.casefold())
    return tuple(int(part) if i % 2 else part for i, part in enumerate(parts)), name


# Every word of the query must appear in the name or in one of the tags
def matches(favourite: Favourite, query: str) -> bool:
    haystack = [favourite.name.casefold(), *(tag.casefold() for tag in favourite.tags)]
    return all(any(word in text for text in haystack) for word in query.casefold().split())


def read_customrp(path: Path) -> list[Favourite]:
    if path.is_dir():
        return load_all(path)

    if path.suffix.lower() == ".crp":
        return [load_preset(path)]

    return [load_settings(path)]


# What export writes, or a whole favourites file
def read_export(path: Path) -> list[Favourite]:
    try:
        return from_text(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        msg = tr("cannot read {path}: {problem}", path=path, problem=e)
        raise StorageError(msg) from e
    except StorageError as e:
        msg = f"{path.name}: {e}"
        raise StorageError(msg) from e


class StudioController:
    def __init__(
        self,
        state: AppState,
        repository: FavouriteRepository,
        presence: BackgroundPresence | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.state: AppState = state
        self.repository: FavouriteRepository = repository
        # None where the window must not start or reach a presence, e.g. in tests
        self.presence: BackgroundPresence | None = presence
        self.switcher: Switcher | None = (
            None if presence is None else Switcher(repository, presence)
        )
        self._clock: Callable[[], datetime] = clock
        # The last one, until it is brought back
        self.deleted: Deleted | None = None

    def load_favourites(self) -> list[Favourite]:
        return sorted(self.repository.all(), key=lambda favourite: sort_key(favourite.name))

    # Read from the store again, so the list's copy never picks up unsaved edits
    def select(self, name: str) -> Favourite:
        favourite = self.repository.get(name)
        self.state.set_current(favourite)
        return favourite

    def new(self) -> None:
        self.state.set_current(Favourite())

    # A loaded favourite saves over itself, a new one needs a name nobody uses yet
    def save_current(self, name: str | None = None) -> Favourite:
        current = self.state.current

        if not current.name:
            self._add_as(current, name or "")
        else:
            try:
                stored = self.repository.get(current.name)
            except FavouriteNotFoundError:
                # Deleted elsewhere since it was loaded, saving brings it back
                self.repository.add(current)
            else:
                written = self.repository.update(self._merged(stored))

                # In place, a widget fetch in progress holds on to the loaded favourite
                for field in fields(Favourite):
                    setattr(current, field.name, getattr(written, field.name))

                self.state.notify()

        self.state.saved()
        return current

    # The next save may replace the conflicting parts, unless they change yet again
    def overwrite(self, conflict: FavouriteConflictError) -> None:
        for part in conflict.parts:
            setattr(self.state.loaded, part, getattr(conflict.stored, part))

    # The loaded favourite carries on under the new name, the stored original stays as it was
    def save_as(self, name: str) -> Favourite:
        current = self.state.current
        self._add_as(current, name)
        self.state.saved()
        return current

    def rename(self, name: str, new_name: str) -> str:
        new_name = new_name.strip()

        if not new_name:
            msg = tr("a favourite needs a name")
            raise ValidationError(msg)

        if new_name == name:
            self.repository.get(name)  # Still fails for a favourite that is gone
            return new_name

        self.repository.rename(name, new_name)

        if name in (last := background.last()):
            background.remember(new_name if each == name else each for each in last)

        if self.state.current.name == name:
            self.state.current.name = new_name
            self.state.changed()

        return new_name

    def duplicate(self, name: str) -> Favourite:
        original = self.repository.get(name)
        taken = {favourite.name for favourite in self.repository.all()}
        now = self._clock()
        copy = replace(
            deepcopy(original), name=free_name(name, taken), created_at=now, updated_at=now
        )
        self.repository.add(copy)
        return copy

    # True when it was the loaded favourite, which then makes way for a blank one
    def delete(self, name: str) -> bool:
        stored = self.repository.get(name)
        self.repository.delete(name)
        current = self.state.current
        loaded = current.name == name
        edits = parts(current) if loaded else None
        self.deleted = Deleted(stored, edits, time.monotonic())

        if loaded:
            self.new()

        return loaded

    # Opens it with its edits when the window still has nothing else, True then
    def undelete(self, deleted: Deleted) -> tuple[str, bool]:
        taken = {favourite.name for favourite in self.repository.all()}
        name = free_name(deleted.favourite.name, taken)
        self.repository.add(replace(deleted.favourite, name=name))
        self.deleted = None
        blank = not self.state.current.name and not self.state.dirty

        if deleted.edits is None or not blank:
            return name, False

        stored = self.repository.get(name)
        edited = replace(deepcopy(stored), **cast("dict[str, Any]", deleted.edits))

        if differing(edited, stored):
            self.state.resume(edited, stored)
        else:
            self.state.set_current(stored)

        return name, True

    # By its ending: the studio's own exports are JSON, anything else comes from CustomRP
    def import_files(self, paths: Sequence[Path]) -> list[str]:
        def read(path: Path) -> list[Favourite]:
            return read_export(path) if path.suffix.lower() == ".json" else read_customrp(path)

        return self._import(paths, read)

    def import_customrp(self, paths: Sequence[Path]) -> list[str]:
        return self._import(paths, read_customrp)

    def import_exports(self, paths: Sequence[Path]) -> list[str]:
        return self._import(paths, read_export)

    # Every file is read before any is added, so a broken one imports nothing
    def _import(self, paths: Sequence[Path], read: Callable[[Path], list[Favourite]]) -> list[str]:
        found = [favourite for path in paths for favourite in read(path)]

        if not found:
            files = ", ".join(path.name for path in paths)
            msg = tr("no favourites found in {files}", files=files)
            raise StorageError(msg)

        taken = {favourite.name for favourite in self.repository.all()}
        names: list[str] = []

        for favourite in found:
            favourite.name = free_name(favourite.name, taken)
            taken.add(favourite.name)
            self.repository.add(favourite)
            names.append(favourite.name)

        return names

    # The stored favourite, like dps fav export
    def export(self, name: str, path: Path) -> None:
        text = to_text([self.repository.get(name)])

        try:
            path.write_text(text, encoding="utf-8", newline="\n")
        except OSError as e:
            msg = tr("cannot write {path}: {problem}", path=path, problem=e)
            raise StorageError(msg) from e

    # Showing and exporting read the store, so only a saved favourite without unsaved changes
    def check_current(self) -> str:
        current = self.state.current

        if not current.name:
            msg = tr("save the favourite first")
            raise ValidationError(msg)

        if self.state.dirty:
            msg = tr("save the changes to '{name}' first", name=current.name)
            raise ValidationError(msg)

        return current.name

    # Blocks for up to a few seconds, the window calls it off the Tk thread
    def show(self, name: str) -> Shown:
        presence = self._presence()

        problem = validate_client_id(self.repository.get(name).presence.client_id)

        # Other problems are left to Discord, most limits are assumed
        if problem is not None:
            msg = tr(
                "cannot show '{name}', check its client ID in the Presence tab: {problem}",
                name=name,
                problem=problem,
            )
            raise ValidationError(msg)

        return presence.show(name)

    # What was on when the computer or the studio stopped, None when something is on already
    def resume(self) -> Shown | None:
        names = background.last()

        if not names or self._presence().status() is not None:
            return None

        return self.show_all(names)

    # One that cannot show does not keep the others back. Returns the last one that shows
    def show_all(self, names: Sequence[str]) -> Shown:
        shown: Shown | None = None
        problem: StudioError | None = None

        for name in names:
            try:
                shown = self.show(name)
            except StudioError as e:
                problem = problem or e

        if shown is None:
            raise problem or RpcError(tr("No presence is running"))

        return shown

    def apply_current(self) -> Shown:
        return self.show(self.check_current())

    # Ends one, or all without a name. Returns the names of those that ended
    def stop(self, name: str | None = None) -> list[str]:
        return self._presence().stop(name)

    def presence_status(self) -> Status | None:
        return None if self.presence is None else self.presence.status()

    def _presence(self) -> BackgroundPresence:
        if self.presence is None:
            msg = tr("showing a presence is not available here")
            raise RpcError(msg)

        return self.presence

    # Parts not edited in the window follow the store
    def _merged(self, stored: Favourite) -> Favourite:
        current = self.state.current
        edited = differing(current, self.state.loaded)
        changed = differing(stored, self.state.loaded)
        clashing = differing(current, stored)
        conflicts = [part for part in edited if part in changed and part in clashing]

        if conflicts:
            raise FavouriteConflictError(stored, conflicts)

        return replace(stored, **{part: getattr(current, part) for part in edited})

    def _add_as(self, favourite: Favourite, name: str) -> None:
        name = name.strip()

        if not name:
            msg = tr("a favourite needs a name")
            raise ValidationError(msg)

        now = self._clock()
        # Written as a copy first, so a refused name leaves the loaded favourite untouched
        self.repository.add(replace(favourite, name=name, created_at=now, updated_at=now))
        favourite.name, favourite.created_at, favourite.updated_at = name, now, now
