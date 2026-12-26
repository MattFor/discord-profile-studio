import queue
import tkinter as tk
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from discord_profile_studio.gui.app import Application
from discord_profile_studio.system.single_instance import Message
from discord_profile_studio.tray.actions import Action, build_menu
from discord_profile_studio.tray.menu import TrayMenu

if TYPE_CHECKING:
    from discord_profile_studio.tray.icon import TrayIcon

# How often the window picks up tray clicks and requests from a second launch
POLL_MS = 200


# Only the Tk thread touches Tk: the tray and a second launch leave work here for poll
class TrayBridge:
    def __init__(
        self,
        root: Application,
        requests: Callable[[], Iterable[Message]],
        *,
        close_to_tray: Callable[[], bool] = lambda: True,
    ) -> None:
        self.root = root
        self.requests = requests
        # Asked on every close, so a setting changed while the window is open counts
        self.close_to_tray: Callable[[], bool] = close_to_tray
        self.tray: TrayIcon | None = None
        self.actions: queue.Queue[Action] = queue.Queue()
        self.closed = False
        self.poll_job: str | None = None
        self.menu_shown: tk.Menu | None = None

    @property
    def tray_alive(self) -> bool:
        return self.tray is not None and self.tray.running

    # Safe from any thread
    def enqueue(self, action: Action) -> None:
        self.actions.put(action)

    def menu(self) -> TrayMenu:
        return build_menu(
            self.enqueue,
            show=self.restore,
            toggle_presence=self.toggle_presence,
            quit_app=self._quit,
        )

    def _quit(self) -> None:
        self.root.request_quit()

    # Safe from any thread
    def popup(self, x: int, y: int) -> None:
        self.enqueue(lambda: self.show_menu(x, y))

    def show_menu(self, x: int, y: int) -> None:
        if self.menu_shown is not None:
            self.menu_shown.destroy()

        self.menu_shown = tk.Menu(self.root, tearoff=False)

        for item in self.menu().items:
            if item.separator:
                self.menu_shown.add_separator()
            else:
                self.menu_shown.add_command(label=item.label, command=item.action or "")

        self.menu_shown.tk_popup(x, y)

    def install(self, *, minimized: bool = False) -> None:
        self.root.on_quit = self.quit
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        if minimized:
            # Without a tray icon a hidden window could only come back through a second launch
            if self.tray_alive:
                self.root.withdraw()
            else:
                self.root.iconify()

        self.poll_job = self.root.after(POLL_MS, self.poll)

    def hide_to_tray(self) -> None:
        self.root.hide()

    def restore(self) -> None:
        self.root.reveal()

    # Without a live tray, or with close_to_tray off, closing quits after the unsaved-changes
    # question
    def on_close(self) -> None:
        if self.tray_alive and self.close_to_tray():
            self.hide_to_tray()
        else:
            self.root.request_quit()

    def toggle_presence(self) -> None:
        if self.root.presence_busy:
            # Tried again at the next poll, what it does depends on how the running task ends
            self.enqueue(self.toggle_presence)
        elif self.root.presence_running:
            self.root.stop_presence()
        else:
            self.root.show_presence()

    def quit(self) -> None:
        if self.tray is not None:
            self.tray.stop()

        self.closed = True

        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)

        self.root.destroy()

    def poll(self) -> None:
        # Rescheduled first so one bad request or action cannot stop polling
        self.poll_job = self.root.after(POLL_MS, self.poll)

        if self.tray is not None and not self.tray.running:
            self.tray = None

            if self.root.state() == "withdrawn":
                self.restore()

        if self.tray is not None:
            self.tray.set_state(connected=self.root.presence_connected)

        for request in self.requests():
            self.root.handle_request(request.get("favourite"))

        # Only what waits now, an action may put itself back for the next poll
        for _ in range(self.actions.qsize()):
            if self.closed:
                return

            action = self.actions.get_nowait()
            action()
