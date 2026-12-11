import queue
import tkinter as tk
from collections.abc import Callable
from threading import Thread

POLL_MS = 50


# Blocking work runs on a thread, after() hands its result back to the Tk thread
def run_in_background[T](
    owner: tk.Misc,
    work: Callable[[], T],
    done: Callable[[T | Exception], None],
    name: str = "dps-gui",
) -> None:
    results: queue.Queue[T | Exception] = queue.Queue(maxsize=1)
    # Polled from the root, never the owner: when done() destroys its owner (a dialog closing on
    # success), tkinter's after() wrapper then deletes its command by name, and that name can
    # already belong to the next poll, which would never run
    root: tk.Misc = owner.nametowidget(".")

    def run() -> None:
        try:
            results.put(work())
        except Exception as e:
            results.put(e)

    def poll() -> None:
        try:
            if not owner.winfo_exists():
                return  # The result has nobody left to show it
        except tk.TclError:
            return  # The whole window is gone

        try:
            result = results.get_nowait()
        except queue.Empty:
            root.after(POLL_MS, poll)
            return

        done(result)

    Thread(target=run, daemon=True, name=name).start()
    root.after(POLL_MS, poll)
