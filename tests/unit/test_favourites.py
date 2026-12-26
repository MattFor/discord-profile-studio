import sys
import tkinter as tk
from tkinter import font as tkfont

import pytest

from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.gui.favourites.hover import HoverPreview
from discord_profile_studio.gui.favourites.item import FavouriteItem, shorten
from discord_profile_studio.gui.favourites.panel import EMPTY, NO_MATCH, FavouritesPanel
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import Favourite

pytestmark = pytest.mark.gui

GAMING = Favourite(name="Gaming", tags=["evening"])
MUSIC = Favourite(name="Music", tags=["evening", "chill"])
OFF_SCREEN = "+-10000+-10000"


class Actions:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.rename_works = True

    def load(self, favourite: Favourite) -> None:
        self.calls.append(("load", favourite.name))

    def rename(self, name: str, new_name: str) -> bool:
        self.calls.append(("rename", f"{name} -> {new_name}"))
        return self.rename_works

    def duplicate(self, name: str) -> None:
        self.calls.append(("duplicate", name))

    def delete(self, name: str) -> None:
        self.calls.append(("delete", name))

    def export(self, name: str) -> None:
        self.calls.append(("export", name))


@pytest.fixture(autouse=True)
def simulated_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    focused: tk.Misc | None = None

    def focus_get(_: tk.Misc) -> tk.Misc | None:
        return focused if focused is not None and focused.winfo_exists() else None

    def focus(widget: tk.Misc) -> None:
        nonlocal focused
        previous, focused = focus_get(widget), widget

        if previous is widget:
            return

        if previous is not None:
            previous.event_generate("<FocusOut>", when="tail")

        widget.event_generate("<FocusIn>", when="tail")

    monkeypatch.setattr(tk.Misc, "focus_set", focus)
    monkeypatch.setattr(tk.Misc, "focus_force", focus)
    monkeypatch.setattr(tk.Misc, "focus_get", focus_get)
    monkeypatch.setattr(tk.Misc, "winfo_pointerxy", lambda _: (0, 0))
    monkeypatch.setattr(tk.Misc, "winfo_containing", lambda *_: None)


@pytest.fixture
def previewed(state: AppState) -> list[str]:
    seen: list[str] = []
    state.subscribe(lambda favourite: seen.append(favourite.name))
    return seen


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def panel(
    root: tk.Tk,
    state: AppState,
    actions: Actions,
    monkeypatch: pytest.MonkeyPatch,
) -> FavouritesPanel:
    monkeypatch.setattr(config, "load", lambda: Settings(hover_preview_delay_ms=0))
    panel = FavouritesPanel(root, state, actions)
    panel.build()
    return panel


@pytest.fixture
def shown(root: tk.Tk, panel: FavouritesPanel, favourite: Favourite) -> FavouritesPanel:
    root.deiconify()
    root.geometry(f"260x400{OFF_SCREEN}")
    panel.pack(fill="both", expand=True)
    panel.populate([favourite, GAMING, MUSIC])
    root.update()
    return panel


def names(panel: FavouritesPanel) -> list[str]:
    return [item.favourite.name for item in panel.visible()]


def press(root: tk.Tk, widget: tk.Misc, key: str) -> None:
    widget.focus_force()
    root.update()
    script = widget.bind(key)
    assert script
    widget.tk.call("bind", str(widget), "<<Press>>", script)
    widget.event_generate("<<Press>>")
    root.update()


def test_entering_waits_for_the_delay_before_previewing(root: tk.Tk, state: AppState):
    hover = HoverPreview(root, state, 60_000)

    hover.enter(GAMING)
    root.update()

    assert state.hovered is None
    assert hover.pending is not None


def test_entering_previews_once_the_delay_passes(root: tk.Tk, state: AppState):
    hover = HoverPreview(root, state, 0)

    hover.enter(GAMING)

    assert state.hovered is None

    root.update()

    assert state.hovered is GAMING
    assert hover.pending is None


def test_moving_between_entries_never_shows_the_current_favourite(
    root: tk.Tk,
    state: AppState,
    previewed: list[str],
):
    hover = HoverPreview(root, state, 0)
    hover.enter(GAMING)
    root.update()

    hover.leave()
    hover.enter(MUSIC)
    root.update()

    assert previewed == ["Gaming", "Music"]


def test_leaving_cancels_a_pending_preview_and_clears_the_shown_one(
    root: tk.Tk,
    state: AppState,
    previewed: list[str],
):
    hover = HoverPreview(root, state, 0)
    hover.enter(GAMING)
    root.update()
    hover.enter(MUSIC)

    hover.leave()
    root.update()

    assert state.hovered is None
    assert previewed == ["Gaming", "Coding"]


def test_cancel_drops_the_pending_preview(root: tk.Tk, state: AppState):
    hover = HoverPreview(root, state, 0)
    hover.enter(GAMING)

    hover.cancel()
    root.update()

    assert state.hovered is None


def test_clear_ends_a_preview_at_once(root: tk.Tk, state: AppState):
    hover = HoverPreview(root, state, 0)
    hover.enter(GAMING)
    root.update()

    hover.clear()

    assert state.hovered is None
    assert hover.pending is None


def test_shorten_keeps_text_that_fits_and_cuts_text_that_does_not(root: tk.Tk):
    font = tkfont.nametofont("TkDefaultFont", root=root)

    assert shorten("Short", font, 500) == "Short"
    cut = shorten("A very long favourite name that does not fit", font, 80)
    assert cut.endswith("\N{HORIZONTAL ELLIPSIS}")
    assert font.measure(cut) <= 80


def test_an_entry_shows_its_name_and_tags(root: tk.Tk):
    item = FavouriteItem(root, MUSIC)
    item.build()

    assert item.name_label.cget("text") == "Music"
    assert item.tags_label is not None
    assert item.tags_label.cget("text") == "evening, chill"


def test_an_entry_without_tags_has_no_tag_line(root: tk.Tk):
    item = FavouriteItem(root, Favourite(name="Plain"))
    item.build()

    assert item.tags_label is None


def test_panel_lists_every_favourite_and_marks_the_loaded_one(
    panel: FavouritesPanel,
    favourite: Favourite,
):
    panel.populate([favourite, GAMING])

    assert names(panel) == ["Coding", "Gaming"]
    assert [item.selected for item in panel.items] == [True, False]
    assert panel.items[0].body.instate(["selected"])
    assert panel.count.cget("text") == "2"


def test_panel_replaces_its_entries_on_every_populate(panel: FavouritesPanel):
    panel.populate([GAMING, MUSIC])

    panel.populate([MUSIC])

    assert [item.favourite for item in panel.items] == [MUSIC]
    assert [child for child in panel.scroll.inner.winfo_children() if child.winfo_manager()] == [
        panel.items[0]
    ]


def test_panel_explains_an_empty_list(panel: FavouritesPanel):
    panel.populate([])

    assert panel.hint.winfo_manager()
    assert panel.hint.cget("text") == EMPTY
    assert panel.items == []


def test_the_filter_matches_names_and_tags(panel: FavouritesPanel, favourite: Favourite):
    panel.populate([favourite, GAMING, MUSIC])

    panel.query.set("evening")
    assert names(panel) == ["Gaming", "Music"]
    assert panel.count.cget("text") == "2 of 3"

    panel.query.set("mus EVEN")
    assert names(panel) == ["Music"]

    panel.query.set("")
    assert names(panel) == ["Coding", "Gaming", "Music"]


def test_a_filter_without_matches_says_so(panel: FavouritesPanel, favourite: Favourite):
    panel.populate([favourite, GAMING])

    panel.query.set("nothing")

    assert names(panel) == []
    assert panel.hint.cget("text") == NO_MATCH.format(query="nothing")


def test_the_placeholder_hides_once_the_filter_has_text(panel: FavouritesPanel):
    assert panel.placeholder.winfo_manager() == "place"

    panel.query.set("x")

    assert not panel.placeholder.winfo_manager()


def test_the_placeholder_shows_while_the_focus_is_in_a_window_tcl_made(
    panel: FavouritesPanel, monkeypatch: pytest.MonkeyPatch
):
    panel.placeholder.place_forget()

    # What Python 3.12 raises while an open ttk.Combobox dropdown has the focus
    def unnamed() -> None:
        name = "popdown"
        raise KeyError(name)

    monkeypatch.setattr(panel, "focus_get", unnamed)

    panel.apply_filter()

    assert panel.placeholder.winfo_manager() == "place"


def test_unsaved_changes_mark_the_loaded_entry(panel: FavouritesPanel, state: AppState):
    panel.populate([state.current, GAMING])

    state.dirty = True
    assert panel.items[0].text == "Coding *"
    assert panel.items[1].text == "Gaming"

    state.saved()
    assert panel.items[0].text == "Coding"


def test_select_moves_the_mark_and_a_new_favourite_marks_none(
    panel: FavouritesPanel,
    state: AppState,
):
    panel.populate([state.current, GAMING])

    state.set_current(GAMING)
    panel.select("Gaming")
    assert [item.selected for item in panel.items] == [False, True]

    state.set_current(Favourite())
    panel.select("")
    assert [item.selected for item in panel.items] == [False, False]


def test_rebuilding_the_list_ends_a_hover_on_a_vanished_entry(
    root: tk.Tk,
    panel: FavouritesPanel,
    state: AppState,
):
    panel.populate([GAMING])
    panel.hover.enter(GAMING)
    root.update()
    assert state.hovered is GAMING

    panel.populate([])
    root.update()

    assert state.hovered is None
    assert panel.cursor is None


# Both on the shown panel: Aqua sends no generated event to a widget that is not shown
def test_hovering_an_entry_previews_it_until_the_pointer_leaves(
    root: tk.Tk,
    shown: FavouritesPanel,
    state: AppState,
    monkeypatch: pytest.MonkeyPatch,
):
    panel = shown
    panel.populate([GAMING])
    root.update()
    label = panel.items[0].name_label

    label.event_generate("<Enter>")
    root.update()

    assert state.hovered is GAMING
    assert panel.items[0].active

    monkeypatch.setattr(panel, "winfo_containing", lambda *_: None)
    label.event_generate("<Leave>")
    root.update()

    assert state.hovered is None
    assert not panel.items[0].active


def test_hovering_the_loaded_entry_previews_the_editor_copy(
    root: tk.Tk,
    shown: FavouritesPanel,
    state: AppState,
):
    panel = shown
    panel.populate([state.current, GAMING])
    root.update()

    panel.items[0].name_label.event_generate("<Enter>")
    root.update()

    assert state.hovered is None
    assert panel.cursor is panel.items[0]


def test_clicking_an_entry_loads_it(root: tk.Tk, shown: FavouritesPanel, actions: Actions):
    label = shown.items[1].name_label

    label.event_generate("<ButtonPress-1>", x=4, y=4)
    label.event_generate("<ButtonRelease-1>", x=4, y=4)
    root.update()

    assert actions.calls == [("load", "Gaming")]
    assert shown.cursor is shown.items[1]


def test_clicking_during_a_hover_never_leaves_the_old_preview_behind(
    root: tk.Tk,
    shown: FavouritesPanel,
    state: AppState,
):
    gaming, music = shown.items[1], shown.items[2]
    gaming.name_label.event_generate("<Enter>")
    root.update()
    assert state.hovered is GAMING

    shown.hover.delay_ms = 60_000
    music.name_label.event_generate("<Enter>")
    music.name_label.event_generate("<ButtonPress-1>", x=4, y=4)
    music.name_label.event_generate("<ButtonRelease-1>", x=4, y=4)
    root.update()

    assert state.hovered is None
    assert shown.hover.pending is None


def test_leaving_the_focused_list_drops_a_preview_not_yet_shown(
    root: tk.Tk,
    shown: FavouritesPanel,
    state: AppState,
    monkeypatch: pytest.MonkeyPatch,
):
    press(root, shown.scroll.canvas, "<Down>")
    shown.still = None
    shown.hover.delay_ms = 60_000
    shown.items[2].name_label.event_generate("<Enter>")
    assert shown.hover.pending is not None

    shown.hover.delay_ms = 0
    monkeypatch.setattr(shown, "winfo_containing", lambda *_: None)
    shown.scroll.canvas.event_generate("<Leave>")
    root.update()

    assert shown.hover.pending is None
    assert state.hovered is None


def test_a_press_dragged_off_the_entry_loads_nothing(
    root: tk.Tk,
    shown: FavouritesPanel,
    actions: Actions,
):
    label = shown.items[1].name_label

    label.event_generate("<ButtonPress-1>", x=4, y=4)
    label.event_generate("<ButtonRelease-1>", x=4, y=-200)
    root.update()

    assert actions.calls == []


def test_up_down_and_return_move_and_load(root: tk.Tk, shown: FavouritesPanel, actions: Actions):
    canvas = shown.scroll.canvas

    press(root, canvas, "<Down>")
    assert shown.cursor is shown.items[1]

    press(root, canvas, "<End>")
    assert shown.cursor is shown.items[2]

    press(root, canvas, "<Up>")
    press(root, canvas, "<Return>")
    assert actions.calls == [("load", "Gaming")]


def test_focusing_the_list_starts_on_the_loaded_entry(root: tk.Tk, shown: FavouritesPanel):
    shown.scroll.canvas.focus_force()
    root.update()

    assert shown.cursor is shown.items[0]
    assert shown.items[0].focused


def test_down_in_the_filter_enters_the_list(root: tk.Tk, shown: FavouritesPanel):
    shown.query.set("evening")

    press(root, shown.search, "<Down>")

    assert root.focus_get() is shown.scroll.canvas
    assert shown.cursor is shown.items[1]


def test_escape_clears_the_filter(root: tk.Tk, shown: FavouritesPanel):
    shown.query.set("evening")

    press(root, shown.search, "<Escape>")

    assert shown.query.get() == ""


@pytest.mark.skipif("sys.platform == 'darwin'", reason="Command-A already selects all")
def test_control_a_selects_the_whole_filter(root: tk.Tk, shown: FavouritesPanel):
    shown.query.set("evening")

    press(root, shown.search, "<Control-a>")

    assert shown.search.selection_present()
    assert shown.search.index("sel.first") == 0
    assert shown.search.index("sel.last") == len("evening")


def test_a_pointer_left_still_by_the_keyboard_does_not_steal_the_cursor(
    root: tk.Tk,
    shown: FavouritesPanel,
):
    canvas = shown.scroll.canvas
    press(root, canvas, "<Down>")

    shown.items[2].name_label.event_generate("<Enter>")
    root.update()

    assert shown.cursor is shown.items[1]


def test_the_cursor_entry_scrolls_into_view(root: tk.Tk, panel: FavouritesPanel):
    root.deiconify()
    panel.pack(fill="both", expand=True)
    root.geometry(f"200x150{OFF_SCREEN}")
    panel.populate([Favourite(name=f"Fav {n}") for n in range(40)])
    root.update()

    press(root, panel.scroll.canvas, "<End>")

    assert panel.cursor is panel.items[-1]
    assert panel.scroll.canvas.yview()[1] == 1.0


def test_the_keyboard_keeps_its_entry_when_the_list_is_reloaded(
    root: tk.Tk, shown: FavouritesPanel, favourite: Favourite
):
    press(root, shown.scroll.canvas, "<End>")

    shown.populate([MUSIC, favourite])

    assert shown.cursor is shown.items[0]
    assert shown.items[0].active


def test_an_entry_the_filter_hides_no_longer_answers_the_keyboard(
    root: tk.Tk, shown: FavouritesPanel, actions: Actions
):
    canvas = shown.scroll.canvas
    press(root, canvas, "<Down>")
    assert shown.cursor is shown.items[1]

    shown.query.set("mus")

    for key in ("<Return>", "<Delete>", "<F2>"):
        press(root, canvas, key)

    assert actions.calls == []
    assert shown.renaming is None


def test_the_keys_do_nothing_in_an_empty_list(
    root: tk.Tk, shown: FavouritesPanel, actions: Actions, monkeypatch: pytest.MonkeyPatch
):
    # Tk only prints an error in a key handler
    errors: list[object] = []
    monkeypatch.setattr(root, "report_callback_exception", lambda *error: errors.append(error))
    shown.populate([])

    for key in ("<Down>", "<End>", "<Return>", "<Delete>", "<F2>", "<Shift-F10>"):
        press(root, shown.scroll.canvas, key)

    assert errors == []
    assert actions.calls == []
    assert shown.cursor is None


def test_enter_in_a_filter_without_matches_stays_in_the_filter(root: tk.Tk, shown: FavouritesPanel):
    shown.query.set("nothing")

    press(root, shown.search, "<Return>")

    assert root.focus_get() is shown.search


def test_escape_in_the_list_clears_the_filter_first_then_the_cursor(
    root: tk.Tk, shown: FavouritesPanel
):
    canvas = shown.scroll.canvas
    shown.query.set("evening")
    press(root, canvas, "<Down>")

    press(root, canvas, "<Escape>")
    assert shown.query.get() == ""
    assert shown.cursor is not None

    press(root, canvas, "<Escape>")
    assert shown.cursor is None


def test_the_menu_key_opens_the_menu_below_the_cursor(
    root: tk.Tk, shown: FavouritesPanel, actions: Actions, monkeypatch: pytest.MonkeyPatch
):
    places: list[tuple[int, int]] = []
    monkeypatch.setattr(shown.menu, "tk_popup", lambda x, y: places.append((x, y)))
    press(root, shown.scroll.canvas, "<Down>")
    item = shown.items[1]

    press(root, shown.scroll.canvas, "<Shift-F10>")
    shown.menu.invoke("Export...")

    [(x, y)] = places
    assert item.winfo_rootx() <= x < item.winfo_rootx() + item.winfo_width()
    assert y == item.winfo_rooty() + item.winfo_height()
    assert actions.calls == [("export", "Gaming")]


def test_moving_within_an_entry_keeps_its_preview(
    root: tk.Tk, shown: FavouritesPanel, state: AppState, monkeypatch: pytest.MonkeyPatch
):
    item = shown.items[1]
    item.name_label.event_generate("<Enter>")
    root.update()
    assert state.hovered is GAMING

    monkeypatch.setattr(shown, "winfo_containing", lambda *_: item.body)
    item.name_label.event_generate("<Leave>")
    root.update()

    assert state.hovered is GAMING


def test_the_pointer_takes_over_again_once_it_moves(
    root: tk.Tk, shown: FavouritesPanel, monkeypatch: pytest.MonkeyPatch
):
    press(root, shown.scroll.canvas, "<Down>")
    monkeypatch.setattr(tk.Misc, "winfo_pointerxy", lambda _: (5, 5))
    monkeypatch.setattr(shown, "winfo_containing", lambda *_: shown.items[2].body)

    shown.items[2].name_label.event_generate("<Motion>", x=5, y=5)
    root.update()

    assert shown.cursor is shown.items[2]


def test_delete_and_duplicate_keys_act_on_the_cursor(
    root: tk.Tk,
    shown: FavouritesPanel,
    actions: Actions,
):
    canvas = shown.scroll.canvas
    modifier = "Command" if root.tk.call("tk", "windowingsystem") == "aqua" else "Control"
    press(root, canvas, "<Down>")

    press(root, canvas, "<Delete>")
    press(root, canvas, f"<{modifier}-d>")

    assert actions.calls == [("delete", "Gaming"), ("duplicate", "Gaming")]


def test_f2_renames_in_place(root: tk.Tk, shown: FavouritesPanel, actions: Actions):
    canvas = shown.scroll.canvas
    press(root, canvas, "<Down>")

    press(root, canvas, "<F2>")
    assert shown.renaming is not None
    _, entry = shown.renaming
    assert entry.get() == "Gaming"

    entry.delete(0, "end")
    entry.insert(0, "Late night")
    press(root, entry, "<Return>")

    assert actions.calls == [("rename", "Gaming -> Late night")]
    assert shown.renaming is None


def test_a_refused_rename_stays_open_with_the_typed_name(
    root: tk.Tk,
    shown: FavouritesPanel,
    actions: Actions,
):
    actions.rename_works = False
    shown.begin_rename(shown.items[1])
    assert shown.renaming is not None
    _, entry = shown.renaming
    entry.delete(0, "end")
    entry.insert(0, "Music")

    press(root, entry, "<Return>")

    assert shown.renaming is not None
    assert shown.renaming[1].get() == "Music"


def test_escape_cancels_a_rename(root: tk.Tk, shown: FavouritesPanel, actions: Actions):
    shown.begin_rename(shown.items[1])
    assert shown.renaming is not None
    _, entry = shown.renaming
    entry.insert(0, "x")

    press(root, entry, "<Escape>")

    assert shown.renaming is None
    assert not entry.winfo_exists()
    assert actions.calls == []


def test_an_unchanged_rename_asks_nothing(root: tk.Tk, shown: FavouritesPanel, actions: Actions):
    shown.begin_rename(shown.items[1])
    assert shown.renaming is not None

    press(root, shown.renaming[1], "<Return>")

    assert actions.calls == []


def test_the_context_menu_acts_on_the_entry_it_was_opened_on(
    root: tk.Tk,
    shown: FavouritesPanel,
    actions: Actions,
    monkeypatch: pytest.MonkeyPatch,
):
    item = shown.items[2]

    if sys.platform != "linux":
        monkeypatch.setattr(shown.menu, "tk_popup", lambda *_: None)

    shown.popup(item, item.winfo_rootx(), item.winfo_rooty())
    root.update()
    assert shown.cursor is item
    shown.menu.unpost()
    root.update()
    labels = [shown.menu.entrycget(i, "label") for i in (0, 1, 2, 3, 5)]
    assert labels == ["Load", "Rename", "Duplicate", "Export...", "Delete"]

    for index in (0, 2, 3, 5):
        shown.target = item
        shown.menu.invoke(index)

    assert actions.calls == [
        ("load", "Music"),
        ("duplicate", "Music"),
        ("export", "Music"),
        ("delete", "Music"),
    ]


def test_the_hover_delay_comes_from_the_settings(
    root: tk.Tk,
    state: AppState,
    actions: Actions,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(config, "load", lambda: Settings(hover_preview_delay_ms=7))
    panel = FavouritesPanel(root, state, actions)

    panel.build()

    assert panel.hover.delay_ms == 7


def test_unreadable_settings_keep_the_default_hover_delay(
    root: tk.Tk,
    state: AppState,
    actions: Actions,
    monkeypatch: pytest.MonkeyPatch,
):
    def broken() -> Settings:
        raise ConfigError

    monkeypatch.setattr(config, "load", broken)
    panel = FavouritesPanel(root, state, actions)

    panel.build()

    assert panel.hover.delay_ms == Settings().hover_preview_delay_ms
