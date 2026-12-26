import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Protocol

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.logging import get
from discord_profile_studio.gui.components.entry import bind_select_all
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.controller import matches
from discord_profile_studio.gui.favourites.hover import HoverPreview
from discord_profile_studio.gui.favourites.item import FavouriteItem
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite

WIDTH = 200
PADDING = 8
EDGE = (8, 12, 4, 8)
ROW_GAP = 2
BAR_GAP = 4
PAGE = 10
EMPTY = tr("No favourites yet. Save one, or import CustomRP presets from the File menu.")
NO_MATCH = tr("No favourite matches {query!r}")
PLACEHOLDER = tr("Filter by name or tag")

log = get(__name__)


class FavouriteActions(Protocol):
    def load(self, favourite: Favourite) -> None: ...

    # False when the name was refused, the edit then stays open
    def rename(self, name: str, new_name: str) -> bool: ...

    def duplicate(self, name: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def export(self, name: str) -> None: ...


def _modifier(widget: tk.Misc) -> tuple[str, str]:
    if widget.tk.call("tk", "windowingsystem") == "aqua":
        return "Command", "Command-"

    return "Control", "Ctrl+"


class FavouritesPanel(ttk.Frame):
    header: ttk.Frame
    count: ttk.Label
    search: ttk.Entry
    placeholder: ttk.Label
    scroll: ScrollableFrame
    hint: ttk.Label
    menu: tk.Menu
    hover: HoverPreview

    def __init__(self, master: tk.Misc, state: AppState, actions: FavouriteActions) -> None:
        super().__init__(master, style="Sidebar.TFrame", padding=EDGE)
        self.state_store = state
        self.actions: FavouriteActions = actions
        self.items: list[FavouriteItem] = []
        self.query = tk.StringVar()
        self.cursor: FavouriteItem | None = None
        self.focused = False
        self.renaming: tuple[FavouriteItem, ttk.Entry] | None = None
        self.target: FavouriteItem | None = None
        # Where the pointer rested at the last key press, an <Enter> from there is the list
        # scrolling under a still pointer and must not move the cursor
        self.still: tuple[int, int] | None = None

    def build(self) -> None:
        try:
            delay_ms = config.load().hover_preview_delay_ms
        except ConfigError:
            log.warning("the settings could not be read, using the default hover delay")
            delay_ms = config.defaults().hover_preview_delay_ms

        self.hover = HoverPreview(self, self.state_store, delay_ms)

        self.header = ttk.Frame(self, style="Sidebar.TFrame")
        self.header.pack(fill="x", pady=(0, 6))
        title = ttk.Label(self.header, text=tr("Favourites"), style="Sidebar.Heading.TLabel")
        title.pack(side="left", padx=(PADDING, 0))
        self.count = ttk.Label(self.header, style="Sidebar.Muted.TLabel")
        self.count.pack(side="left", padx=(8, 0))

        self.search = ttk.Entry(self, textvariable=self.query, style="Sidebar.TEntry")
        self.search.pack(fill="x", pady=(0, 6))
        self.placeholder = ttk.Label(self.search, text=PLACEHOLDER, style="Placeholder.TLabel")
        self.placeholder.bind("<Button-1>", lambda _: self.search.focus_set())
        self.query.trace_add("write", lambda *_: self.apply_filter())
        self.search.bind("<FocusIn>", lambda _: self._show_placeholder(), add="+")
        self.search.bind("<FocusOut>", lambda _: self._show_placeholder(), add="+")
        self.search.bind("<Down>", lambda _: self._enter_list())
        self.search.bind("<Return>", lambda _: self._enter_list())
        self.search.bind("<KP_Enter>", lambda _: self._enter_list())
        self.search.bind("<Escape>", lambda _: self.query.set(""))
        bind_select_all(self.search)

        self.scroll = ScrollableFrame(self, surface="Sidebar")
        self.scroll.build()
        self.scroll.canvas.configure(width=WIDTH, takefocus=1)
        self.scroll.pack(fill="both", expand=True)
        self.hint = ttk.Label(self.scroll.inner, style="Sidebar.Muted.TLabel", justify="left")
        self.scroll.canvas.bind("<Configure>", lambda e: self._wrap_hint(e.width), add="+")

        self._build_menu()
        self._bind_keys()

        unwatch = self.state_store.watch(self.refresh_marks)
        self.bind("<Destroy>", lambda e: unwatch() if e.widget is self else None, add="+")
        self._show_placeholder()
        self._show_hint()

    def populate(self, favourites: list[Favourite]) -> None:
        # The entries are rebuilt, so a hover or an edit on a vanished one must not stick
        self.cancel_rename()
        self.hover.clear()
        cursor = self.cursor.favourite.name if self.cursor is not None else None
        self.cursor = None

        for item in self.items:
            item.destroy()

        self.items = []

        for favourite in favourites:
            item = FavouriteItem(self.scroll.inner, favourite)
            item.build()
            self._bind_item(item)
            self.items.append(item)

        self.apply_filter()

        if cursor is not None and self.focused:
            self.set_cursor(self.find(cursor), keyboard=True, preview=False)

    def find(self, name: str) -> FavouriteItem | None:
        return next((item for item in self.items if item.favourite.name == name), None)

    def visible(self) -> list[FavouriteItem]:
        return [item for item in self.items if item.winfo_manager()]

    def select(self, name: str) -> None:
        self.refresh_marks()
        item = self.find(name)

        if item is not None and item.winfo_manager():
            self.scroll.reveal(item)

    # The loaded favourite carries the accent bar, and a star while it has unsaved changes
    def refresh_marks(self) -> None:
        for item in self.items:
            loaded = self._is_loaded(item.favourite.name)
            item.set_selected(selected=loaded)
            item.set_unsaved(unsaved=loaded and self.state_store.dirty)

    def apply_filter(self) -> None:
        query = self.query.get()

        for item in self.items:
            item.pack_forget()

        shown = [item for item in self.items if matches(item.favourite, query)]

        for index, item in enumerate(shown):
            item.pack(fill="x", padx=(0, BAR_GAP), pady=(ROW_GAP if index else 0, 0))

        if self.cursor is not None and self.cursor not in shown:
            self.set_cursor(None)

        total = len(self.items)
        self.count.configure(
            text=tr("{count} of {total}", count=len(shown), total=total)
            if query.strip()
            else str(total)
        )
        self._show_placeholder()
        self._show_hint()
        self.refresh_marks()

    def set_cursor(
        self,
        item: FavouriteItem | None,
        *,
        keyboard: bool = False,
        preview: bool = True,
    ) -> None:
        if self.cursor is not None and self.cursor is not item:
            self.cursor.set_active(active=False)

        self.cursor = item

        if item is None:
            if preview:
                self.hover.leave()
            return

        item.set_active(active=True, focused=self.focused)

        if keyboard:
            self.still = self.winfo_pointerxy()
            self.scroll.reveal(item)

        if preview:
            self.hover.enter(self._preview_of(item))

    def move(self, step: int) -> None:
        shown = self.visible()

        if not shown:
            return

        index = shown.index(self.cursor) + step if self.cursor in shown else 0
        self.set_cursor(shown[max(0, min(index, len(shown) - 1))], keyboard=True)

    def activate(self, item: FavouriteItem | None = None) -> None:
        item = item or self.cursor

        if item is None:
            return

        self.hover.cancel()
        self.actions.load(item.favourite)
        # Whatever was previewed before the click, the preview now follows the editor
        self.hover.clear()

    def begin_rename(self, item: FavouriteItem | None = None, text: str | None = None) -> None:
        item = item or self.cursor or self.find(self.state_store.current.name)

        if item is None or not item.winfo_manager():
            return

        self.cancel_rename()
        self.scroll.reveal(item)
        entry = ttk.Entry(item, style="Rename.TEntry")
        bind_select_all(entry)
        entry.insert(0, item.favourite.name if text is None else text)
        entry.select_range(0, "end")
        entry.icursor("end")
        entry.place(in_=item, bordermode="outside", relwidth=1.0, relheight=1.0)
        entry.bind("<Return>", lambda _: self.commit_rename(keep_open=True))
        entry.bind("<KP_Enter>", lambda _: self.commit_rename(keep_open=True))
        entry.bind("<Escape>", lambda _: self._cancel_and_return())
        entry.bind("<FocusOut>", lambda _: self.commit_rename(keep_open=False))
        entry.focus_set()
        self.renaming = (item, entry)

    def commit_rename(self, *, keep_open: bool) -> str:
        if self.renaming is None:
            return "break"

        item, entry = self.renaming
        old, new = item.favourite.name, entry.get().strip()
        self.cancel_rename()

        if not new or new == old:
            self.scroll.canvas.focus_set()
            return "break"

        if self.actions.rename(old, new):
            self.scroll.canvas.focus_set()
            self.set_cursor(self.find(new), keyboard=True, preview=False)
        elif keep_open:
            self.begin_rename(self.find(old), new)

        return "break"

    def cancel_rename(self) -> None:
        if self.renaming is not None:
            _, entry = self.renaming
            self.renaming = None
            entry.destroy()

    def popup(self, item: FavouriteItem, x: int, y: int) -> None:
        self.target = item
        self.set_cursor(item, preview=False)

        try:
            self.menu.tk_popup(x, y)
        finally:
            self.menu.grab_release()

    def _build_menu(self) -> None:
        _, label = _modifier(self)
        self.menu = tk.Menu(self, tearoff=False)
        self.menu.bind("<Unmap>", lambda _: self.after_idle(self._check_pointer))
        self.menu.add_command(label=tr("Load"), command=lambda: self._on_target(self.activate))
        self.menu.add_command(
            label=tr("Rename"), accelerator="F2", command=lambda: self._on_target(self.begin_rename)
        )
        self.menu.add_command(
            label=tr("Duplicate"),
            accelerator=f"{label}D",
            command=lambda: self._on_target(lambda i: self.actions.duplicate(i.favourite.name)),
        )
        self.menu.add_command(
            label=tr("Export..."),
            command=lambda: self._on_target(lambda i: self.actions.export(i.favourite.name)),
        )
        self.menu.add_separator()
        self.menu.add_command(
            label=tr("Delete"),
            accelerator="Del",
            command=lambda: self._on_target(lambda i: self.actions.delete(i.favourite.name)),
        )

    def _on_target(self, action: Callable[[FavouriteItem], object]) -> None:
        item, self.target = self.target, None

        if item is not None and item.winfo_exists():
            action(item)

    def _bind_keys(self) -> None:
        canvas = self.scroll.canvas
        modifier, _ = _modifier(self)
        on_cursor: dict[str, Callable[[FavouriteItem], object]] = {
            "<F2>": self.begin_rename,
            "<Delete>": lambda i: self.actions.delete(i.favourite.name),
            f"<{modifier}-d>": lambda i: self.actions.duplicate(i.favourite.name),
            "<Shift-F10>": self._popup_at,
            "<Key-Menu>": self._popup_at,
        }
        moves = {"<Up>": -1, "<Down>": 1, "<Prior>": -PAGE, "<Next>": PAGE}

        for sequence, step in moves.items():
            canvas.bind(sequence, lambda _, step=step: self._key(lambda: self.move(step)))

        canvas.bind("<Home>", lambda _: self._key(lambda: self.move(-len(self.items))))
        canvas.bind("<End>", lambda _: self._key(lambda: self.move(len(self.items))))

        for sequence in ("<Return>", "<KP_Enter>", "<space>"):
            canvas.bind(sequence, lambda _: self._key(self.activate))

        for sequence, action in on_cursor.items():
            canvas.bind(sequence, lambda _, action=action: self._key(self._with_cursor(action)))

        canvas.bind("<Escape>", lambda _: self._key(self._escape))
        canvas.bind("<FocusIn>", lambda _: self._focus(focused=True))
        canvas.bind("<FocusOut>", lambda _: self._focus(focused=False))
        canvas.bind("<Leave>", lambda _: self.after_idle(self._check_pointer), add="+")

    def _bind_item(self, item: FavouriteItem) -> None:
        # Tk 8.6 on macOS reports the right button as 2, later versions as 3
        aqua = self.tk.call("tk", "windowingsystem") == "aqua"
        menu_buttons = (
            ("<Button-2>", "<Button-3>", "<Control-Button-1>") if aqua else ("<Button-3>",)
        )

        for part in item.parts:
            part.bind("<Enter>", lambda _, item=item: self._pointer_over(item))
            part.bind("<Motion>", lambda _, item=item: self._pointer_over(item))
            part.bind("<Leave>", lambda _: self.after_idle(self._check_pointer))
            part.bind("<ButtonPress-1>", lambda _, item=item: self._press(item))
            part.bind("<ButtonRelease-1>", lambda e, item=item: self._release(item, e))

            for sequence in menu_buttons:
                part.bind(sequence, lambda e, item=item: self.popup(item, e.x_root, e.y_root))

    def _key(self, action: Callable[[], object]) -> str:
        action()
        return "break"

    def _with_cursor(self, action: Callable[[FavouriteItem], object]) -> Callable[[], None]:
        def run() -> None:
            item = self.cursor or self.find(self.state_store.current.name)

            if item is not None and item.winfo_manager():
                action(item)

        return run

    def _popup_at(self, item: FavouriteItem) -> None:
        self.scroll.reveal(item)
        self.popup(item, item.winfo_rootx() + PADDING, item.winfo_rooty() + item.winfo_height())

    def _escape(self) -> None:
        if self.query.get():
            self.query.set("")
        else:
            self.set_cursor(None)

    def _focus(self, *, focused: bool) -> None:
        self.focused = focused

        if focused and self.cursor is None:
            current = self.find(self.state_store.current.name)
            shown = self.visible()
            start = current if current in shown else (shown[0] if shown else None)
            self.set_cursor(start, keyboard=True)
        elif self.cursor is not None:
            self.cursor.set_active(active=True, focused=focused)

        if not focused:
            self.after_idle(self._check_pointer)

    def _enter_list(self) -> str:
        shown = self.visible()

        if shown:
            self.scroll.canvas.focus_set()
            self.set_cursor(shown[0], keyboard=True)

        return "break"

    def _pointer_over(self, item: FavouriteItem) -> None:
        pointer = self.winfo_pointerxy()

        if self.still is not None:
            if pointer == self.still:
                return

            self.still = None
        elif item is self.cursor:
            return

        self.set_cursor(item)

    # Leave events also come from moving between the parts of one entry
    def _check_pointer(self) -> None:
        if not self.winfo_exists() or self.renaming is not None:
            return

        x, y = self.winfo_pointerxy()
        under = self.winfo_containing(x, y)
        # An open context menu keeps the row it was opened on, its own Unmap checks again
        owners = (str(self.scroll.canvas), str(self.menu))
        inside = under is not None and str(under).startswith(owners)

        if inside:
            return

        if self.focused:
            # The keyboard keeps its cursor, the preview ends, a pending one included
            self.hover.leave()
        else:
            self.set_cursor(None)

    # The cursor first, so the focus that follows does not scroll to the loaded entry
    def _press(self, item: FavouriteItem) -> None:
        self.set_cursor(item, preview=False)
        self.scroll.canvas.focus_set()

    @staticmethod
    def _contains(widget: tk.Misc, x_root: int, y_root: int) -> bool:
        left, top = widget.winfo_rootx(), widget.winfo_rooty()
        return (
            left <= x_root < left + widget.winfo_width()
            and top <= y_root < top + widget.winfo_height()
        )

    def _release(self, item: FavouriteItem, event: "tk.Event[tk.Misc]") -> None:
        # A press dragged off the entry is no click
        if self._contains(item, event.x_root, event.y_root) and self._contains(
            self.scroll.canvas, event.x_root, event.y_root
        ):
            self.set_cursor(item, preview=False)
            self.activate(item)

    def _is_loaded(self, name: str) -> bool:
        current = self.state_store.current.name
        return bool(current) and name == current

    # The loaded entry previews the editor's copy, which holds the unsaved edits
    def _preview_of(self, item: FavouriteItem) -> Favourite | None:
        return None if self._is_loaded(item.favourite.name) else item.favourite

    def _cancel_and_return(self) -> str:
        self.cancel_rename()
        self.scroll.canvas.focus_set()
        return "break"

    def _show_placeholder(self) -> None:
        if self.query.get() or self._searching():
            self.placeholder.place_forget()
        else:
            # Leaves the rounded border of the entry free on both sides
            self.placeholder.place(x=7, rely=0.5, anchor="w", relwidth=1.0, width=-14)

    def _searching(self) -> bool:
        try:
            return self.focus_get() is self.search
        except KeyError:
            # Python 3.12 cannot name a window Tcl made: an open dropdown, a Tk dialog
            return False

    def _show_hint(self) -> None:
        if self.items and self.visible():
            self.hint.pack_forget()
            return

        query = self.query.get().strip()
        self.hint.configure(text=NO_MATCH.format(query=query) if self.items else EMPTY)
        self.hint.pack(fill="x", padx=PADDING, pady=PADDING)

    def _wrap_hint(self, width: int) -> None:
        # The label keeps 4 pixels around its text
        self.hint.configure(wraplength=max(width - 2 * PADDING - 4, 80))
