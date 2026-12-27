import gc
import threading
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.prompt import TextPrompt, ask_text
from discord_profile_studio.gui.components.scrollable import RISE, ScrollableFrame
from discord_profile_studio.gui.components.status_bar import StatusBar, sentence
from discord_profile_studio.gui.components.tooltip import Tooltip
from tests.conftest import Clock, frames

pytestmark = pytest.mark.gui


# The windows of earlier tests would else be collected in a worker thread, which Tk makes wait
@pytest.fixture(autouse=True)
def no_leftovers() -> None:
    gc.collect()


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
    assert bar.message_label.cget("style") == "Message.Error.TLabel"

    bar.set_message("Saved Coding")
    assert bar.message_label.cget("style") == "Message.TLabel"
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


def test_a_tooltip_at_the_bottom_of_the_screen_stays_on_it_beside_the_widget(root: tk.Tk):
    root.geometry(f"200x40+40+{root.winfo_screenheight() - 50}")
    root.deiconify()
    button = ttk.Button(root, text="Save")
    button.pack()
    root.update()
    tip = Tooltip(button, "Save the favourite\nand what changed in it")

    tip.show()
    root.update()

    assert tip.window is not None
    top = tip.window.winfo_rooty()
    bottom = top + tip.window.winfo_height()
    button_top = button.winfo_rooty()
    assert 0 <= top < bottom <= root.winfo_screenheight()
    assert bottom <= button_top or top >= button_top + button.winfo_height()
    tip.hide()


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


# The dialog blocks until it closes, so the answer comes from a timer
def asked(root: tk.Tk, answer: Callable[[TextPrompt], None]) -> str | None:
    waited = 0

    def reply() -> None:
        nonlocal waited
        [prompt] = [child for child in root.winfo_children() if isinstance(child, TextPrompt)]

        # A busy machine shows it late; after 10 s it goes, so a test fails and does not hang
        if not prompt.winfo_viewable() and waited < 50:
            waited += 1
            root.after(200, reply)
            return

        try:
            answer(prompt)
        finally:
            if prompt.winfo_exists():
                prompt.destroy()

    root.after(200, reply)
    return ask_text(root, "Rename", "New name", "Coding")


def test_a_dialog_belongs_to_its_window_only_while_that_shows(root: tk.Tk):
    hidden = TextPrompt(root, "Save", "Name")
    hidden.build()
    assert not str(hidden.transient())

    root.deiconify()
    root.update()
    shown = TextPrompt(root, "Save", "Name")
    shown.build()
    assert str(shown.transient()) == str(root)


def test_asking_for_a_text_holds_the_window_until_the_answer(root: tk.Tk):
    root.geometry("700x500+60+40")
    root.deiconify()
    root.update()
    seen: list[tuple[str, bool, int]] = []

    def answer(prompt: TextPrompt) -> None:
        middle = prompt.winfo_rootx() + prompt.winfo_width() // 2
        owner = root.winfo_rootx() + root.winfo_width() // 2
        seen.append((prompt.title(), root.grab_current() is prompt, abs(middle - owner)))
        prompt.value.set("Late night")
        prompt.ok()

    assert asked(root, answer) == "Late night"

    [(title, held, off_centre)] = seen
    assert title == "Rename"
    assert held
    assert off_centre <= 20
    assert root.grab_current() is None


@pytest.mark.parametrize("hidden", [True, False])
def test_a_question_is_on_the_screen_wherever_its_window_is(root: tk.Tk, *, hidden: bool):
    if not hidden:
        root.geometry("120x80+0+0")
        root.deiconify()
        root.update()

    places: list[tuple[int, int, int, int]] = []

    def answer(prompt: TextPrompt) -> None:
        left, top = prompt.winfo_rootx(), prompt.winfo_rooty()
        places.append((left, top, left + prompt.winfo_width(), top + prompt.winfo_height()))
        prompt.cancel()

    assert asked(root, answer) is None

    [(left, top, right, bottom)] = places
    assert left >= 0
    assert top >= 0
    assert right <= root.winfo_screenwidth()
    assert bottom <= root.winfo_screenheight()


def wheel_down(root: tk.Tk, widget: tk.Misc) -> None:
    if root.tk.call("tk", "windowingsystem") == "x11":
        widget.event_generate("<Button-5>")
    else:
        widget.event_generate("<MouseWheel>", delta=-120)

    root.update()


def test_the_wheel_scrolls_only_the_frame_under_the_pointer(root: tk.Tk):
    # Away from the pointer, which starts in the middle of the screen
    root.geometry("200x150+0+0")
    root.deiconify()
    frame = ScrollableFrame(root)
    frame.build()
    frame.pack(fill="both", expand=True)
    rows = [ttk.Label(frame.inner, text=f"row {n}") for n in range(30)]

    for row in rows:
        row.pack()

    root.update()
    wheel_down(root, rows[0])
    assert frame.canvas.yview()[0] == 0

    frame.event_generate("<Enter>")
    wheel_down(root, rows[0])
    scrolled = frame.canvas.yview()[0]
    assert scrolled > 0

    frame.event_generate("<Leave>")
    wheel_down(root, rows[0])
    assert frame.canvas.yview()[0] == scrolled


def test_the_wheel_moves_nothing_while_everything_fits(root: tk.Tk):
    root.geometry("200x150")
    root.deiconify()
    frame = ScrollableFrame(root)
    frame.build()
    frame.pack(fill="both", expand=True)
    row = ttk.Label(frame.inner, text="one")
    row.pack()
    root.update()
    top = row.winfo_rooty()

    frame.event_generate("<Enter>")
    wheel_down(root, row)

    assert row.winfo_rooty() == top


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


def test_a_secret_is_hidden_and_keeps_its_spaces(root: tk.Tk):
    prompt = TextPrompt(root, "Token store", "Passphrase")
    prompt.secret = True
    prompt.build()
    prompt.value.set(" pass phrase ")

    assert prompt.entry.cget("show") not in {"", " "}
    prompt.ok()
    assert prompt.result == " pass phrase "


@pytest.fixture
def long_frame(root: tk.Tk) -> ScrollableFrame:
    root.geometry("200x150")
    root.deiconify()
    frame = ScrollableFrame(root)
    frame.build()
    frame.pack(fill="both", expand=True)

    for n in range(30):
        ttk.Label(frame.inner, text=f"row {n}").pack()

    root.update()
    return frame


def test_a_view_glides_to_a_widget_and_the_scrollbar_stops_it(
    long_frame: ScrollableFrame, clock: Clock
):
    last = long_frame.inner.winfo_children()[-1]
    long_frame.reveal(last)
    frames(long_frame)
    clock.now = 0.05
    frames(long_frame)
    halfway = long_frame.canvas.yview()[1]
    assert long_frame.canvas.yview()[0] > 0
    assert halfway < 1

    long_frame.glide.jump("moveto", 0)
    clock.now = 9
    frames(long_frame)
    assert long_frame.canvas.yview()[0] == 0


def test_a_new_page_rises_into_its_place(long_frame: ScrollableFrame, clock: Clock):
    long_frame.canvas.yview_moveto(1)

    long_frame.turn()
    frames(long_frame)
    assert long_frame.canvas.yview()[0] == 0
    assert long_frame.inner.winfo_y() == RISE

    clock.now = 9
    frames(long_frame)
    assert long_frame.inner.winfo_y() == 0
