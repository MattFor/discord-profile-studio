import contextlib
import sys
import tkinter as tk
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from tkinter import filedialog
from typing import Any

from discord_profile_studio.core import logging
from discord_profile_studio.gui.components.background import run_in_background

log = logging.get(__name__)

# The name of a kind of file, and its patterns
type Kinds = Sequence[tuple[str, tuple[str, ...]]]

GLOB = 0
# Tk draws a file dialog of its own on Linux, so the one of the desktop goes first there
DESKTOP = sys.platform == "linux"


def open_files(parent: tk.Misc, title: str, kinds: Kinds, *, several: bool = True) -> list[Path]:
    def stock() -> Iterable[str]:
        if several:
            return filedialog.askopenfilenames(parent=parent, title=title, filetypes=kinds)

        return [filedialog.askopenfilename(parent=parent, title=title, filetypes=kinds)]

    return _choose(
        parent, "OpenFile", title, {"multiple": ("b", several), "filters": _filters(kinds)}, stock
    )


def open_folder(parent: tk.Misc, title: str) -> Path | None:
    def stock() -> Iterable[str]:
        return [filedialog.askdirectory(parent=parent, title=title)]

    picked = _choose(parent, "OpenFile", title, {"directory": ("b", True)}, stock)
    return picked[0] if picked else None


def save_file(parent: tk.Misc, title: str, name: str, kinds: Kinds) -> Path | None:
    def stock() -> Iterable[str]:
        return [
            filedialog.asksaveasfilename(
                parent=parent,
                title=title,
                initialfile=name,
                defaultextension=Path(name).suffix,
                filetypes=kinds,
            )
        ]

    options = {"current_name": ("s", name), "filters": _filters(kinds)}
    return next(iter(_choose(parent, "SaveFile", title, options, stock)), None)


def folder(parent: tk.Misc, title: str) -> Path | None:
    def stock() -> Iterable[str]:
        return [filedialog.askdirectory(parent=parent, title=title, mustexist=True)]

    options = {"directory": ("b", True)}
    return next(iter(_choose(parent, "OpenFile", title, options, stock)), None)


def _filters(kinds: Kinds) -> tuple[str, Any]:
    return "a(sa(us))", [(name, [(GLOB, each) for each in patterns]) for name, patterns in kinds]


def _choose(
    parent: tk.Misc,
    method: str,
    title: str,
    options: dict[str, Any],
    stock: Callable[[], Iterable[str]],
) -> list[Path]:
    if DESKTOP:
        result = _desktop(parent.winfo_toplevel(), method, title, options)

        if not isinstance(result, Exception):
            return result

        log.debug("no file dialog of the desktop: %s", result)

    # Tk answers with an empty text for no file
    return [Path(path) for path in stock() if path]


# The window keeps drawing but takes no clicks and no keys, as behind any other dialog
def _desktop(
    window: tk.Tk | tk.Toplevel, method: str, title: str, options: dict[str, Any]
) -> list[Path] | Exception:
    # Only there on Linux
    from discord_profile_studio.system import portal  # noqa: PLC0415

    handle = _handle(window)
    results: list[list[Path] | Exception] = []
    before = window.focus_get()
    # Takes the keys, and goes with the window too, so quitting from the tray ends the wait
    waiting = tk.Frame(window)
    waiting.bindtags((str(waiting),))
    waiting.place(width=1, height=1)
    waiting.update_idletasks()
    waiting.focus_set()

    def finished(result: list[Path] | Exception) -> None:
        results.append(result)
        waiting.destroy()

    run_in_background(
        window, lambda: portal.choose(method, handle, title, options), finished, "dps-files"
    )
    window.tk.call("tk", "busy", "hold", window)

    try:
        window.wait_window(waiting)
    finally:
        with contextlib.suppress(tk.TclError):
            window.tk.call("tk", "busy", "forget", window)
            (before or window).focus_set()

    return results[0] if results else []


# Of the window that the window manager knows, which Tk puts around its own
def _handle(window: tk.Misc) -> str:
    from Xlib.display import Display  # noqa: PLC0415

    display = Display(window.winfo_screen())

    try:
        inner = display.create_resource_object("window", window.winfo_id())
        return f"x11:{inner.query_tree().parent.id:x}"
    finally:
        display.close()
