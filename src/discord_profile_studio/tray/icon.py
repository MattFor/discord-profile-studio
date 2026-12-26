import threading
from collections.abc import Callable

from discord_profile_studio.assets import tray_icon
from discord_profile_studio.core.paths import APP_NAME
from discord_profile_studio.tray.backends.base import TrayBackend
from discord_profile_studio.tray.backends.factory import select
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

STOP_TIMEOUT = 5.0


class TrayIcon:
    def __init__(self, menu: TrayMenu, backend: TrayBackend | None = None) -> None:
        self.menu = menu
        self.backend = backend
        self.running = False

        self._lifecycle = threading.Lock()
        self._lock = threading.Lock()
        self._stopping = False
        self._in_backend = False
        self._generation = 0
        self._thread: threading.Thread | None = None

        self._tooltip = APP_NAME
        self._connected = False
        self._activate: Callable[[], None] | None = None

    def start(self) -> None:
        with self._lifecycle:
            with self._lock:
                if self.running or (self._thread is not None and self._thread.is_alive()):
                    return

                if self.backend is None:
                    self.backend = select()

                backend = self.backend
                self._generation += 1
                generation = self._generation
                self.running = True
                self._stopping = False
                self._in_backend = False
                self._thread = threading.Thread(
                    target=self._run,
                    args=(backend, generation),
                    name="tray_icon",
                    daemon=True,
                )
                thread = self._thread

            thread.start()

    def stop(self) -> None:
        with self._lifecycle:
            with self._lock:
                if not self.running:
                    return

                self.running = False
                self._stopping = True
                in_backend = self._in_backend
                backend = self.backend
                thread = self._thread

            if in_backend and backend is not None:
                backend.stop()

            if thread is not None:
                thread.join(timeout=STOP_TIMEOUT)

                if not thread.is_alive():
                    with self._lock:
                        if self._thread is thread:
                            self._thread = None

    def set_tooltip(self, text: str) -> None:
        if text == self._tooltip:
            return

        self._tooltip = text
        self._refresh()

    def set_state(self, *, connected: bool) -> None:
        if connected == self._connected:
            return

        self._connected = connected
        self._refresh()

    def notify(self, title: str, message: str) -> bool:
        backend = self.backend
        return self.running and backend is not None and backend.notify(title, message)

    def on_activate(self, callback: Callable[[], None]) -> None:
        self._activate = callback
        self._refresh()

    # Once the icon has started, the backend is known then
    def on_popup(self, callback: Callable[[int, int], None]) -> None:
        if self.backend is not None:
            self.backend.popup = callback

    def _run(self, backend: TrayBackend, generation: int) -> None:
        with self._lock:
            if self._stopping or generation != self._generation:
                if generation == self._generation:
                    self.running = False
                    self._thread = None
                return

            self._in_backend = True

        try:
            backend.run(self._compose(), tray_icon(connected=self._connected), self._tooltip)
        finally:
            with self._lock:
                if generation == self._generation:
                    self._in_backend = False
                    self.running = False
                    self._thread = None

    def _refresh(self) -> None:
        backend = self.backend
        if backend is None or not self.running:
            return

        backend.update(self._compose(), tray_icon(connected=self._connected), self._tooltip)

    def _compose(self) -> TrayMenu:
        if self._activate is None:
            return self.menu

        entry = TrayMenuItem(
            label=APP_NAME,
            action=self._activate,
            default=True,
            visible=False,
        )

        return TrayMenu(items=[entry, *self.menu.items])
