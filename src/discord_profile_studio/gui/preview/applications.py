import re
import tkinter as tk
from collections.abc import Callable

from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.rpc.assets import CLIENT_ID, Application, application

# Quiet time before a lookup, so an ID being typed is looked up once
DEBOUNCE_MS = 500
UNKNOWN = Application("", "")


# The name and icon of applications, which Discord shows for a presence without its own
class ApplicationStore:
    def __init__(self, owner: tk.Misc, on_change: Callable[[], None]) -> None:
        self.owner: tk.Misc = owner
        # Called on the Tk thread once an application arrived
        self.on_change: Callable[[], None] = on_change
        # Unknown while one is looked up, and when Discord has none
        self.found: dict[str, Application] = {}
        self.timer: str | None = None

    def get(self, client_id: str) -> Application:
        if client_id not in self.found and re.fullmatch(CLIENT_ID, client_id):
            self.close()
            self.timer = self.owner.after(DEBOUNCE_MS, self._look_up, client_id)

        return self.found.get(client_id, UNKNOWN)

    # The network may be back
    def retry(self) -> None:
        self.found = {key: value for key, value in self.found.items() if value != UNKNOWN}

    def close(self) -> None:
        if self.timer is not None:
            self.owner.after_cancel(self.timer)
            self.timer = None

    def _look_up(self, client_id: str) -> None:
        self.timer = None
        self.found[client_id] = UNKNOWN

        def arrived(result: Application | Exception) -> None:
            if isinstance(result, Application):
                self.found[client_id] = result
                self.on_change()

        run_in_background(self.owner, lambda: application(client_id), arrived, "dps-application")
