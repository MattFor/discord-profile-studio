from collections.abc import Callable
from copy import deepcopy

from discord_profile_studio.gui.history import History, Parts, differing, parts
from discord_profile_studio.models.favourite import Favourite

Listener = Callable[[Favourite], None]
Watcher = Callable[[], None]


class AppState:
    def __init__(self) -> None:
        self.current: Favourite = Favourite()
        # The stored content the edits started from
        self.loaded: Favourite = deepcopy(self.current)
        self.hovered: Favourite | None = None
        self.history: History = History(self.current)
        self._dirty: bool = False
        self._listeners: list[Listener] = []
        self._watchers: list[Watcher] = []

    @property
    def previewed(self) -> Favourite:
        return self.current if self.hovered is None else self.hovered

    # Sections set it on every keystroke, watchers only hear when it flips
    @property
    def dirty(self) -> bool:
        return self._dirty

    @dirty.setter
    def dirty(self, value: bool) -> None:
        if value == self._dirty:
            return

        self._dirty = bool(value)
        self.changed()

    # Listeners get the previewed favourite whenever it or its content changes
    def subscribe(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)

        return lambda: self._listeners.remove(listener)

    def notify(self) -> None:
        self.history.record(self.current)

        # A copy, so a listener may unsubscribe while being called
        for listener in list(self._listeners):
            listener(self.previewed)

    # Watchers hear when the loaded favourite, its name or its unsaved state changes
    def watch(self, watcher: Watcher) -> Callable[[], None]:
        self._watchers.append(watcher)

        return lambda: self._watchers.remove(watcher)

    def changed(self) -> None:
        for watcher in list(self._watchers):
            watcher()

    def set_current(self, favourite: Favourite) -> None:
        self.current = favourite
        self.loaded = deepcopy(favourite)
        self.history.start(favourite)
        self._dirty = False
        self.notify()
        self.changed()

    # Unsaved edits from an earlier window, undo goes back to what they started from
    def resume(self, current: Favourite, loaded: Favourite) -> None:
        self.current, self.loaded = current, loaded
        self.history.start(loaded)
        self._dirty = True
        self.notify()
        self.changed()

    # The parts that changed, empty when there is nothing to undo or redo
    def undo(self) -> list[str]:
        return self._restore(self.history.step(-1))

    def redo(self) -> list[str]:
        return self._restore(self.history.step(1))

    # In place, a widget fetch in progress holds on to the loaded favourite
    def _restore(self, step: Parts | None) -> list[str]:
        if step is None:
            return []

        before = parts(self.current)

        for part, value in step.items():
            setattr(self.current, part, value)

        self._dirty = bool(differing(self.current, self.loaded))
        self.notify()
        self.changed()

        return [part for part, value in step.items() if value != before[part]]

    # The loaded favourite was written, its name may be new too
    def saved(self) -> None:
        self.loaded = deepcopy(self.current)
        self._dirty = False
        self.changed()

    def set_hovered(self, favourite: Favourite | None) -> None:
        self.hovered = favourite
        self.notify()
