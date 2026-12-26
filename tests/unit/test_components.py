import threading
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.prompt import TextPrompt
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.components.status_bar import StatusBar, sentence
from discord_profile_studio.gui.components.tooltip import Tooltip

pytestmark = pytest.mark.gui


def pump(root: tk.Tk, done: Callable[[], bool], timeout: float = 3) -> None:
    deadline = time.monotonic() + timeout

    while not done() and time.monotonic() < deadline:
        root.update()
        time.sleep(0.01)

    assert done()


def test_sentence_capitalises_only_the_first_letter():
    assert sentence("no favourite named 'x'") == "No favourite named 'x'"
    assert sentence("") == ""


def test_the_status_bar_shows_messages_errors_and_the_presence(root: tk.Tk):
    bar = StatusBar(root)
    bar.build()

    bar.set_message("could not save", error=True)
    assert bar.message.get() == "Could not save"
    assert bar.message_label.cget("style") == "Error.TLabel"

    bar.set_message("Saved Coding")
    assert bar.message_label.cget("style") == "TLabel"
    assert not bar.error

    bar.set_presence("Showing Coding, connected to Discord", connected=True)
    assert bar.presence.get() == "Showing Coding, connected to Discord"
    assert bar.connected.get()


def test_a_tooltip_waits_then_shows_and_hides(root: tk.Tk):
    root.deiconify()
    button = ttk.Button(root, text="Save")
    button.pack()
    root.update()
    tip = Tooltip(button, "Save the favourite", delay_ms=0)

    button.event_generate("<Enter>")
    pump(root, lambda: tip.window is not None)

    assert tip.window is not None
    [label] = tip.window.winfo_children()[0].winfo_children()
    assert label.cget("text") == "Save the favourite"

    button.event_generate("<Leave>")
    root.update()
    assert tip.window is None


def test_a_click_cancels_a_pending_tooltip(root: tk.Tk):
    # Aqua sends no generated event to a widget that is not shown
    root.deiconify()
    button = ttk.Button(root, text="Save")
    button.pack()
    root.update()
    tip = Tooltip(button, "Save", delay_ms=60_000)

    tip.schedule()
    assert tip.pending is not None
    button.event_generate("<ButtonPress-1>")

    assert tip.pending is None


def test_a_tooltip_text_can_change_with_the_widget(root: tk.Tk):
    text = ["first"]
    tip = Tooltip(ttk.Label(root), lambda: text[0])

    text[0] = "second"

    assert tip.current_text() == "second"


def test_an_empty_tooltip_shows_nothing(root: tk.Tk):
    tip = Tooltip(ttk.Label(root), "")

    tip.show()

    assert tip.window is None


def test_background_work_returns_on_the_tk_thread(root: tk.Tk):
    results: list[tuple[object, bool]] = []
    tk_thread = threading.current_thread()

    run_in_background(
        root,
        lambda: 42,
        lambda result: results.append((result, threading.current_thread() is tk_thread)),
    )
    pump(root, lambda: bool(results))

    assert results == [(42, True)]


def test_background_errors_come_back_as_values(root: tk.Tk):
    results: list[object] = []

    def broken() -> int:
        msg = "boom"
        raise RuntimeError(msg)

    run_in_background(root, broken, results.append)
    pump(root, lambda: bool(results))

    assert isinstance(results[0], RuntimeError)


def test_background_results_for_a_destroyed_owner_are_dropped(root: tk.Tk):
    results: list[object] = []
    owner = ttk.Frame(root)
    gate = threading.Event()

    run_in_background(owner, lambda: gate.wait(2), results.append)
    owner.destroy()
    gate.set()
    time.sleep(0.1)
    root.update()

    assert results == []


def test_work_started_by_a_result_that_closes_its_owner_still_finishes(root: tk.Tk):
    window = tk.Toplevel(root)
    tab = ttk.Frame(window)
    results: list[object] = []

    def round_trip() -> None:
        dialog = tk.Toplevel(window)
        before = len(results)

        def close(_: object) -> None:
            dialog.destroy()
            run_in_background(tab, lambda: "reloaded", results.append)

        run_in_background(dialog, lambda: None, close)
        pump(root, lambda: len(results) > before)

    for _ in range(30):
        round_trip()

    assert results == ["reloaded"] * 30
    window.destroy()


def test_the_prompt_refuses_what_the_check_rejects(root: tk.Tk):
    theme.apply(root, "dark")
    prompt = TextPrompt(root, "Save", "Name", "Coding", lambda text: "taken" if text else None)
    prompt.build()

    prompt.ok()

    assert prompt.winfo_exists()
    assert prompt.problem.cget("text") == "Taken"
    assert prompt.entry.instate(["invalid"])

    prompt.value.set("")
    prompt.ok()

    assert prompt.result == ""


def test_the_prompt_strips_the_answer_and_cancel_gives_none(root: tk.Tk):
    first = TextPrompt(root, "Save", "Name", "  Coding  ")
    first.build()
    first.ok()
    assert first.result == "Coding"

    second = TextPrompt(root, "Save", "Name")
    second.build()
    second.cancel()
    assert second.result is None


def test_a_scrollable_frame_hides_its_scrollbar_while_everything_fits(root: tk.Tk):
    theme.apply(root, "dark")
    root.deiconify()
    root.geometry("200x150")
    frame = ScrollableFrame(root)
    frame.build()
    frame.pack(fill="both", expand=True)
    ttk.Label(frame.inner, text="one").pack()
    root.update()

    assert frame.scrollbar.cget("style") == "Idle.Vertical.TScrollbar"

    for n in range(30):
        ttk.Label(frame.inner, text=f"row {n}").pack()

    root.update()

    assert frame.scrollbar.cget("style") == "Vertical.TScrollbar"


def test_a_scrollable_frame_follows_a_theme_switch(root: tk.Tk):
    theme.apply(root, "dark")
    frame = ScrollableFrame(root)
    frame.build()

    theme.apply(root, "light")
    root.update()

    assert str(frame.canvas.cget("background")) == theme.palette("light")["background"]


@pytest.mark.parametrize("name", theme.THEMES)
def test_a_scrollable_frame_takes_the_colour_of_its_surface(root: tk.Tk, name: str):
    # Aqua lays out no canvas that is not on the screen
    root.deiconify()
    theme.apply(root, "dark")
    frame = ScrollableFrame(root, surface="Panel")
    frame.build()
    frame.pack()

    theme.apply(root, name)
    root.update()

    assert str(frame.canvas.cget("background")) == theme.palette(name)["panel"]
    assert frame.inner.cget("style") == "Panel.TFrame"
    assert frame.scrollbar.cget("style") == "Panel.Idle.Vertical.TScrollbar"
