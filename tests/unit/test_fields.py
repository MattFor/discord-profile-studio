import tkinter as tk
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.editor.fields import (
    ButtonRow,
    LabelledCombo,
    LabelledEntry,
    side_by_side,
)

pytestmark = pytest.mark.gui

MODES = ["None", "Since start", "Custom"]


def combo(master: tk.Misc, *, editable: bool = False) -> LabelledCombo:
    field = LabelledCombo(master, "Time", MODES, editable=editable)
    field.build()
    field.pack(fill="x")
    return field


def test_a_combo_lists_its_values_and_shows_the_one_set(root: tk.Tk):
    field = combo(root)

    field.variable.set("Since start")

    assert list(field.combo.cget("values")) == MODES
    assert field.combo.get() == "Since start"
    assert field.combo.current() == 1


@pytest.mark.skipif("sys.platform == 'darwin'", reason="Command-A already selects all")
def test_control_a_selects_the_whole_value(root: tk.Tk):
    root.deiconify()
    field = LabelledEntry(root, "Details", limit=None)
    field.build()
    field.pack()
    field.variable.set("Writing docs")
    field.entry.focus_force()
    root.update()

    field.entry.event_generate("<Control-a>")

    assert field.entry.selection_get() == "Writing docs"


def test_choosing_from_a_combo_sets_its_variable(root: tk.Tk):
    field = combo(root)

    field.combo.current(2)

    assert field.variable.get() == "Custom"


@pytest.mark.parametrize(("editable", "expected"), [(False, "None"), (True, "xNone")])
def test_only_an_editable_combo_takes_typed_text(root: tk.Tk, *, editable: bool, expected: str):
    root.deiconify()
    field = combo(root, editable=editable)
    field.variable.set("None")
    root.update()
    field.combo.focus_force()
    root.update()
    field.combo.icursor(0)
    field.combo.selection_clear()

    field.combo.event_generate("<Key>", keysym="x")

    assert field.variable.get() == expected


def test_new_choices_keep_the_typed_value(root: tk.Tk):
    field = combo(root, editable=True)
    field.variable.set("my_logo")

    field.set_values(["cover art", "icon"])

    assert field.values == ["cover art", "icon"]
    assert list(field.combo.cget("values")) == ["cover art", "icon"]
    assert field.variable.get() == "my_logo"


@pytest.mark.parametrize("editable", [False, True])
def test_a_marked_combo_shows_its_problem_until_cleared(root: tk.Tk, *, editable: bool):
    field = combo(root, editable=editable)

    field.mark("Choose a time")
    shown = field.note.winfo_manager(), field.problem.get(), field.combo.instate(["invalid"])
    field.mark(None)

    assert shown == ("grid", "Choose a time", True)
    assert not field.note.winfo_manager()
    assert field.problem.get() == ""
    assert not field.combo.instate(["invalid"])
    assert field.combo.instate(["!readonly" if editable else "readonly"])


def test_a_combo_lines_up_with_an_entry(root: tk.Tk):
    root.deiconify()
    root.geometry("500x200")
    entry = LabelledEntry(root, "Name")
    entry.build()
    entry.pack(fill="x")
    field = combo(root)
    root.update()

    assert field.combo.winfo_rootx() == entry.entry.winfo_rootx()
    assert field.combo.winfo_width() == entry.entry.winfo_width()


def test_the_wheel_over_a_combo_scrolls_the_form_and_keeps_the_value(root: tk.Tk):
    root.deiconify()
    root.geometry("400x150")
    scroll = ScrollableFrame(root)
    scroll.build()
    scroll.pack(fill="both", expand=True)
    field = combo(scroll.inner)
    tk.Frame(scroll.inner, height=1000).pack()
    field.variable.set("Since start")
    root.update()
    scroll.event_generate("<Enter>")
    field.combo.focus_force()
    root.update()

    field.combo.event_generate("<MouseWheel>", delta=-120)
    root.update()

    assert field.variable.get() == "Since start"
    assert scroll.canvas.canvasy(0) > 0


def test_the_down_key_still_opens_the_list_of_a_combo(root: tk.Tk):
    root.deiconify()
    field = combo(root)
    root.update()
    field.combo.focus_force()
    root.update()
    popdown = root.tk.call("ttk::combobox::PopdownWindow", field.combo)
    native = not int(root.tk.call("winfo", "exists", f"{popdown}.f.l"))
    posted: list[tuple[str, ...]] = []

    # Aqua on Tk 9 lists the values in a native menu, its post holds the test until it closes
    if native:
        menu = f"{popdown}.menu"
        root.tk.call("rename", menu, f"{menu}.real")

        def stand_in(*args: str) -> object:
            if args[0] == "post":
                posted.append(args)
                return ""

            return root.tk.call(f"{menu}.real", *args)

        root.tk.createcommand(menu, stand_in)

    field.combo.event_generate("<Down>")
    root.update()

    if native:
        assert posted
    else:
        assert root.tk.call("winfo", "ismapped", popdown)


@pytest.mark.parametrize(("index", "number"), [(0, 1), (1, 2)])
def test_a_button_row_is_numbered_from_one(root: tk.Tk, index: int, number: int):
    row = ButtonRow(root, index)

    assert row.label.label == f"Button {number} label"
    assert row.url.label == f"Button {number} URL"


def test_a_button_row_carries_long_values_both_ways(root: tk.Tk):
    row = ButtonRow(root, 0)
    row.build()
    url = "https://example.com/" + "x" * 600

    row.label.variable.set("Watch " * 30)
    row.url.variable.set(url)
    shown = row.label.entry.get(), row.url.entry.get()
    row.label.entry.delete(0, "end")
    row.label.entry.insert(0, "Join")

    assert shown == ("Watch " * 30, url)
    assert row.label.variable.get() == "Join"
    assert row.url.variable.get() == url


def test_each_half_of_a_button_row_is_marked_on_its_own(root: tk.Tk):
    row = ButtonRow(root, 0)
    row.build()

    row.url.mark("Add a link")
    marked = row.label.entry.instate(["invalid"]), row.url.entry.instate(["invalid"])
    row.url.mark(None)
    row.label.mark("Add a label")

    assert marked == (False, True)
    assert row.label.problem.get() == "Add a label"
    assert row.label.entry.instate(["invalid"])
    assert not row.url.entry.instate(["invalid"])
    assert not row.url.note.winfo_manager()


def test_a_labelled_entry_cuts_text_to_its_limit(root: tk.Tk):
    field = LabelledEntry(root, "Name", limit=5)
    field.build()

    field.variable.set("abcdefgh")

    assert field.variable.get() == "abcde"


def test_fields_take_the_styles_of_their_surface(root: tk.Tk):
    entry = LabelledEntry(root, "Name", stacked=True, surface="Panel")
    choice = LabelledCombo(root, "Time", MODES, stacked=True, surface="Panel")

    for field, control in ((entry, "Panel.TEntry"), (choice, "Panel.TCombobox")):
        field.build()

        assert field.cget("style") == "Panel.TFrame"
        assert field.caption.cget("style") == "Panel.TLabel"
        assert field.entry.cget("style") == control
        assert field.note.cget("style") == "Panel.Error.TLabel"


def test_a_caption_is_shown_while_the_label_still_names_the_field(root: tk.Tk):
    field = LabelledEntry(root, "Large image link", caption="Link")
    field.build()

    assert field.caption.cget("text") == "Link"
    assert field.label == "Large image link"


def test_a_long_caption_above_a_narrow_field_wraps(root: tk.Tk):
    root.deiconify()
    root.geometry("200x300")
    short = LabelledEntry(root, "Name", stacked=True)
    long = LabelledEntry(root, "A name much longer than the field below it", stacked=True)

    for field in (short, long):
        field.build()
        field.pack(fill="x")

    root.update()

    assert long.caption.winfo_height() > short.caption.winfo_height()


@pytest.mark.parametrize("stacked", [True, False])
def test_a_note_wraps_as_soon_as_its_whole_text_no_longer_fits(root: tk.Tk, *, stacked: bool):
    theme.apply(root, "dark")
    root.deiconify()
    field = LabelledEntry(root, "Start", stacked=stacked)
    field.build()
    field.pack(fill="x")
    field.mark("Expected a time like 2026-01-31 18:30:00")
    needed = ttk.Label(root, text=field.problem.get(), style="Error.TLabel").winfo_reqwidth()
    beside = 0 if stacked else field.caption.winfo_reqwidth()
    heights: list[int] = []

    for spare in (0, -1):
        root.geometry(f"{beside + needed + spare}x300")
        root.update()
        assert field.note.winfo_width() == needed + spare
        heights.append(field.note.winfo_height())

    assert heights[1] > heights[0]


def test_two_fields_stand_side_by_side_and_stack_when_narrow(root: tk.Tk):
    root.deiconify()
    frame = ttk.Frame(root)
    frame.pack(fill="both", expand=True)
    first, second = (LabelledEntry(frame, name, stacked=True) for name in ("Size", "Maximum"))
    first.build()
    second.build()
    side_by_side(frame, first, second)

    root.geometry("900x300")
    root.update()
    assert first.winfo_y() == second.winfo_y()
    assert first.winfo_width() == second.winfo_width()

    root.geometry("200x300")
    root.update()
    assert second.winfo_y() > first.winfo_y()
    assert first.winfo_width() == second.winfo_width() == frame.winfo_width()

    root.geometry("900x300")
    root.update()
    assert first.winfo_y() == second.winfo_y()


def test_a_stacked_button_row_puts_its_halves_side_by_side(root: tk.Tk):
    root.deiconify()
    root.geometry("900x300")
    row = ButtonRow(root, 0, stacked=True, surface="Panel")
    row.build()
    row.pack(fill="x")
    root.update()

    assert row.cget("style") == "Panel.TFrame"
    assert row.label.winfo_y() == row.url.winfo_y()
