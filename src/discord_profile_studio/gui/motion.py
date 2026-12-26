import time
import tkinter as tk
from collections.abc import Callable
from typing import Final

FRAME_MS: Final[int] = 16
# A pane that slides, a mark that moves, and the small answers to the pointer
SLIDE_MS: Final[int] = 260
MOVE_MS: Final[int] = 220
QUICK_MS: Final[int] = 130

type Step = Callable[[float], object]


class _Switch:
    on: bool = False


# Off until the launcher or the View menu turns it on, everything then lands at once
def enabled() -> bool:
    return _Switch.on


def enable(*, on: bool) -> None:
    _Switch.on = on


# Leaves at full speed and settles
def eased(part: float) -> float:
    return 1 - (1 - part) ** 3


def between(start: float, end: float, part: float) -> float:
    return start + (end - start) * part


def blend(start: str, end: str, part: float) -> str:
    pairs = [(int(start[i : i + 2], 16), int(end[i : i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(between(a, b, part)):02x}" for a, b in pairs)


# One thing that moves. The clock says how far it is, so a slow computer shows fewer frames and
# never takes longer, and a new run takes over from the one going on
class Motion:
    def __init__(self, widget: tk.Misc) -> None:
        self.widget = widget
        self.job: str | None = None
        self.last: Callable[[], None] | None = None
        widget.bind("<Destroy>", self._destroyed, add="+")

    @property
    def running(self) -> bool:
        return self.last is not None

    # step gets how far the motion is, from 0 to 1, and always ends with 1
    def run(self, step: Step, ms: int = MOVE_MS, done: Callable[[], object] | None = None) -> None:
        self.stop()

        def last() -> None:
            self.stop()
            step(1)

            if done is not None:
                done()

        # Nobody sees it move in a window that is hidden
        if not enabled() or not self.widget.winfo_viewable():
            last()
            return

        self.last = last
        start = 0.0

        # The window first lays out and draws what the motion starts with, as a new page can take a
        # while. The first round sizes it, the second one draws what is in it
        def settled() -> None:
            self.job = self.widget.after(1, begin)

        def begin() -> None:
            nonlocal start
            start = time.perf_counter()
            frame()

        def frame() -> None:
            now = time.perf_counter()
            part = (now - start) * 1000 / ms

            if part >= 1:
                last()
                return

            self.job = None
            step(eased(part))
            # Drawn now, so the time it takes counts towards this frame
            self.widget.update_idletasks()

            if self.last is last and self.job is None:
                spent = round((time.perf_counter() - now) * 1000)
                self.job = self.widget.after(max(FRAME_MS - spent, 1), frame)

        step(0)
        self.job = self.widget.after_idle(settled)

    # Leaves everything where it is
    def stop(self) -> None:
        if self.job is not None:
            self.widget.after_cancel(self.job)

        self.job = self.last = None

    # Goes to the end at once
    def finish(self) -> None:
        if self.last is not None:
            self.last()

    def _destroyed(self, event: "tk.Event[tk.Misc]") -> None:
        if event.widget is self.widget:
            self.stop()
