import importlib
import re
import sys
import tkinter as tk
import webbrowser
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import ImageTk

from discord_profile_studio.assets import ICON, ICON_MACOS, ICON_SMALL
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import (
    ConfigError,
    FavouriteNotFoundError,
    StudioError,
)
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.gui import files, fonts, layout, motion, theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.accent_dialog import AccentDialog
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.header import Header
from discord_profile_studio.gui.components.icon_button import IconButton
from discord_profile_studio.gui.components.prompt import ask_text
from discord_profile_studio.gui.components.status_bar import StatusBar, sentence
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.controller import (
    Deleted,
    FavouriteConflictError,
    StudioController,
)
from discord_profile_studio.gui.editor.fields import LabelledField
from discord_profile_studio.gui.editor.panel import TAB_OF, EditorPanel
from discord_profile_studio.gui.editor.sections.account import AccountSection
from discord_profile_studio.gui.editor.sections.profile import ProfileSection
from discord_profile_studio.gui.editor.sections.rpc import RpcSection
from discord_profile_studio.gui.editor.sections.widgets import WidgetsSection
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.gui.favourites.panel import FavouritesPanel
from discord_profile_studio.gui.favourites.strip import FavouritesStrip
from discord_profile_studio.gui.guide import Guide
from discord_profile_studio.gui.history import differing
from discord_profile_studio.gui.layout import WindowLayout
from discord_profile_studio.gui.motion import QUICK_MS, SLIDE_MS, Motion, between
from discord_profile_studio.gui.preview.panel import PreviewPanel
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.gui.tour import Stop, Tour
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.rpc.background import Shown, Status
from discord_profile_studio.storage import draft
from discord_profile_studio.storage.document import free_name
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system import login, monitors
from discord_profile_studio.system.launcher import TITLE, WINDOW_CLASS

BUSY = "The presence is busy, try again in a moment"
NEW_NAME = "New favourite"
PRESENCE_POLL_MS = 3000
# From an edit to its draft on the disk
DRAFT_MS = 1000
# After the window has opened, while nobody is likely to be clicking yet
PREPARE_MS = 300
# After the window is first seen, so the quick guide comes to a window that stands still
GREET_MS = 700
# How often a request from a second launch checks whether the dialog in its way has closed
PENDING_MS = 200
SASH_TAG = "DpsSash"
# A binding on the window itself also runs for everything in it
WINDOW_TAG = "DpsWindow"
UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]+')

# More favourites than this do not fit in a menu
LISTED = 25
JSON = ("*.json",)
IMPORTS = [
    ("Favourites", (*JSON, "*.crp", "*.config")),
    ("Discord Profile Studio exports", JSON),
    ("CustomRP presets", ("*.crp",)),
    ("CustomRP settings", ("*.config",)),
    ("All files", ("*",)),
]
EXPORTS = [("Favourites", JSON), ("All files", ("*",))]
NO_FAVOURITES = "No favourites yet"

ISSUES_URL = "https://github.com/MattFor/discord-profile-studio/issues"
SUPPORT_URL = "https://ko-fi.com/mattfor"

type Notify = Callable[[str, str], bool]

log = get(__name__)


def file_name(name: str) -> str:
    return UNSAFE.sub("_", name).strip(" .") or "favourite"


def describe(error: Exception) -> str:
    return str(error) if isinstance(error, StudioError) else unexpected(error)


class Application(tk.Tk):
    paned: ttk.PanedWindow
    # The left pane holds the favourites, or the strip while they are folded
    side: ttk.Frame
    strip: FavouritesStrip
    favourites: FavouritesPanel
    header: Header
    editor: EditorPanel
    preview: PreviewPanel
    presence_menu: tk.Menu
    preview_pane: ttk.Frame
    show_button: ttk.Button
    stop_button: ttk.Button

    # Nothing here reaches a presence, the notifier or the saved layout unless it is handed in
    def __init__(
        self,
        state: AppState | None = None,
        controller: StudioController | None = None,
        *,
        layout_file: Path | None = None,
        draft_file: Path | None = None,
        notify: Notify | None = None,
    ) -> None:
        with fonts.bundled():
            super().__init__(className=WINDOW_CLASS)
            # Tk looks for its fonts at the first use of one
            self.tk.call("font", "metrics", "TkDefaultFont")

        self.state_store = state or AppState()
        self.controller = controller or StudioController(
            self.state_store, FavouriteRepository(favourites_file())
        )
        self.layout_file = layout_file
        self.draft_file = draft_file
        self.draft_job: str | None = None
        self.notify: Notify | None = notify
        self.status = StatusBar(self)
        # What each tab shows in the right column: the preview or its aside, and its actions
        self.columns: dict[Section, tuple[ttk.Frame, ttk.Frame | None]] = {}
        self.theme_name = tk.StringVar(value=theme.DEFAULT)
        self.aqua = self.tk.call("tk", "windowingsystem") == "aqua"
        self.modal_depth = 0
        self.guide: Guide | None = None
        self.tour: Tour | None = None
        self.sliding = Motion(self)
        # How far the favourites are open, 1 when they are
        self.unfolded = 0.0
        # A one-item tuple, since a request without a favourite is still a request
        self.pending: tuple[str | None] | None = None
        self.on_quit: Callable[[], None] = self.destroy
        self.presence_status: Status | None = None
        self.presence_busy = False
        self.polling = False
        self.poll_job: str | None = None
        self.stopping = False
        # What the last show or stop left running, until a status check from after it answers
        self.presence_left: bool | None = None
        # Shows and stops finished, a status check that started before one may answer for before
        self.presence_tasks: int = 0
        self.wanted = (layout.FAVOURITES_WIDTH, layout.PREVIEW_MIN_WIDTH)
        self.minimums: layout.Minimums = (
            layout.FAVOURITES_MIN_WIDTH,
            layout.EDITOR_MIN_WIDTH,
            layout.PREVIEW_MIN_WIDTH,
        )
        self.normal = WindowLayout()
        self.folded = tk.BooleanVar(value=self.normal.folded)
        # Of the check marks in the menus
        self.animated = tk.BooleanVar(value=motion.enabled())
        self.close_to_tray = tk.BooleanVar(value=True)
        self.autostart = tk.BooleanVar(value=False)
        self.autoconnect = tk.BooleanVar(value=False)
        self.opened = tk.StringVar()
        self.fit_job: str | None = None

    @property
    def message(self) -> tk.StringVar:
        return self.status.message

    @property
    def presence_running(self) -> bool:
        if self.presence_left is not None:
            return self.presence_left

        return self.presence_status is not None

    @property
    def presence_connected(self) -> bool:
        return self.presence_status is not None and self.presence_status.connected

    # Our own dialogs count through dialog(), anyone else's through the grab it holds
    @property
    def modal(self) -> bool:
        return self.modal_depth > 0 or bool(self.grabbed())

    # The window holding a grab, Tk's own dialogs included, which tkinter cannot name
    def grabbed(self) -> str:
        windows = self.tk.splitlist(self.tk.call("grab", "current"))
        return str(windows[0]) if windows else ""

    def build(self) -> None:
        # Invisible until it is complete, or it would open empty and fill in piece by piece
        x11 = self.tk.call("tk", "windowingsystem") == "x11"
        before = self.wm_state()

        # X11 drops the setting while the window does not exist there yet
        if x11:
            self.withdraw()
            self.update_idletasks()

        self.wm_attributes("-alpha", 0)

        if x11:
            self.wm_state(before)

        # The large picture is the icon in the Dock on macOS, the others need a small one too
        files = (ICON_MACOS,) if self.aqua else (ICON, ICON_SMALL)
        # Through Pillow like every other image: Tk's own reader failed now and then on Windows
        self.icons = [ImageTk.PhotoImage(file=file, master=self) for file in files]
        self.iconphoto(True, *map(str, self.icons))  # noqa: FBT003

        self.theme_name.set(theme.apply(self, *self._saved_theme()))
        self._build_header()
        self.header.pack(side="top", fill="x")
        self.status.build()
        self._build_buttons()
        self.status.pack(side="bottom", fill="x")

        self.paned = ttk.PanedWindow(self, orient="horizontal")
        self.paned.pack(fill="both", expand=True, padx=layout.PADDING, pady=layout.PADDING)

        self._build_side()
        self.paned.add(self.side, weight=0)

        self.editor = EditorPanel(self.paned, self.state_store, self.dialog)
        self.editor.build()
        self.paned.add(self.editor, weight=1)
        self.preview_pane = self._build_preview()
        self.paned.add(self.preview_pane, weight=0)
        # The right column starts level with the form, below the tabs
        for tab in self.editor.sections.values():
            tab.bind(
                "<Configure>",
                lambda e: self.preview_pane.configure(padding=(0, e.y, 0, 0)),
                add="+",
            )

        # Tab follows the stacking order, so the bottom row comes last
        self.status.lift()
        self._connect_tabs()

        # The preview scrolls to what the selected editor tab edits, or gives way to its aside
        self.editor.notebook.bind("<<NotebookTabChanged>>", lambda _: self.show_section(), add="+")
        self.show_section()

        self.state_store.watch(self.refresh_title)
        self.restore_layout()
        self.refresh_title()
        self.list_favourites()
        self._presence_controls()

        if self.draft_file is not None:
            self._recover(self.draft_file)
            self.state_store.watch(self._keep_draft)
            self.state_store.subscribe(lambda _: self._keep_draft())

        self.protocol("WM_DELETE_WINDOW", self.request_quit)
        self.after_idle(self.poll_presence)
        # The first round sizes the panes, the second lays out and draws what is in them
        self.after_idle(lambda: self.after_idle(self._appear))

    def _connect_tabs(self) -> None:
        for tab in self.editor.sections.values():
            match tab:
                case RpcSection():
                    for picker in tab.pickers:
                        picker.on_listed = self.preview.retry_names
                case WidgetsSection():
                    tab.on_selected = self.preview.select_widget

                    if tab.opened:
                        self.preview.select_widget(tab.cards.index(tab.opened))
                case ProfileSection():
                    tab.on_use = self.use_profile
                case _:
                    pass

    # What a crash or a logout left unsaved. A favourite asked for at the start comes after it
    def _recover(self, path: Path) -> None:
        asked = self.open_name

        try:
            found = draft.read(path)
        except StudioError as e:
            log.warning("%s", e)
            return

        if found is None:
            return

        self.state_store.resume(*found)
        self.editor.read()
        name = self.open_name
        self.favourites.select(name)
        self.report(f"Brought back the unsaved {f'changes to {name}' if name else 'favourite'}")

        if asked and asked != name:
            self.after_idle(self.load, asked)

    def _keep_draft(self) -> None:
        if self.draft_file is None:
            return

        if not self.state_store.dirty:
            self.draft_file.unlink(missing_ok=True)
        elif self.draft_job is None:
            self.draft_job = self.after(DRAFT_MS, self._write_draft, self.draft_file)

    def _write_draft(self, path: Path) -> None:
        self.draft_job = None

        if self.state_store.dirty:
            try:
                draft.write(path, self.state_store.current, self.state_store.loaded)
            except StudioError as e:
                log.warning("%s", e)

    def _appear(self) -> None:
        self.update_idletasks()
        Motion(self).run(lambda part: self.wm_attributes("-alpha", part), QUICK_MS)
        self.after(PREPARE_MS, self._prepare_themes)

    # Drawn ahead, so the first switch is as quick as the next ones
    def _prepare_themes(self) -> None:
        for name in theme.THEMES:
            theme.prepare(self, name, theme.accent(self))

    def _build_buttons(self) -> None:
        row = self.status.buttons
        self.show_button = ttk.Button(row, text="Show presence", command=self.show_presence)
        self.stop_button = ttk.Button(row, text="Stop", command=self.stop_presence)
        save_as = ttk.Button(row, text="Save as...", command=self.save_as)
        save = ttk.Button(row, text="Save", command=self.save)
        save.configure(style="Header.Accent.TButton")

        for button in (self.show_button, self.stop_button, save_as):
            button.configure(style="Header.TButton")

        for button in (self.show_button, self.stop_button, save_as, save):
            button.pack(side="left", padx=(8, 0))

        Tooltip(
            self.show_button,
            "Show the loaded favourite's Rich Presence on the Discord profile (F5)",
        )
        Tooltip(
            self.stop_button,
            f"Stop the presence running in the background ({self.shift_label()}F5)",
        )

    def _build_side(self) -> None:
        self.side = ttk.Frame(self.paned, style="Sidebar.TFrame")
        self.strip = FavouritesStrip(self.side, lambda: self.fold(folded=False))
        self.strip.build()

        self.favourites = FavouritesPanel(self.side, self.state_store, self)
        self.favourites.build()
        fold = IconButton(
            self.favourites.header,
            icons.FOLD,
            "Fold the favourites",
            lambda: self.fold(folded=True),
        )
        fold.pack(side="right")
        new = ttk.Button(
            self.favourites.header, text="New", style="Sidebar.Toolbutton", command=self.new
        )
        new.pack(side="right")
        Tooltip(new, f"Start a blank favourite ({self.key_label('N')})")

    def fold(self, *, folded: bool) -> None:
        self.folded.set(folded)
        shown, hidden = self.favourites, self.strip
        focus: ttk.Widget = self.favourites.search

        if folded:
            shown, hidden, focus = hidden, shown, self.strip.button

        # Keys must not go on to a widget that is out of sight
        if str(self.focus_lastfor()).startswith(f"{hidden}."):
            focus.focus_set()

        start, end = self.unfolded, 0 if folded else 1
        # The list keeps its width and follows the edge, like a drawer
        self.strip.pack_forget()
        width = self._widths(self.paned.winfo_width(), folded=False)[0]
        self.favourites.place(relx=1, anchor="ne", width=width, relheight=1)

        def step(part: float) -> None:
            self.unfolded = between(start, end, part)
            self.fit_panes()

        def rest() -> None:
            self.favourites.place_forget()
            shown.pack(fill="both", expand=True)

        self.sliding.run(step, SLIDE_MS, rest)

    def _build_preview(self) -> ttk.Frame:
        pane = ttk.Frame(self.paned)
        pane.rowconfigure(0, weight=1)
        pane.columnconfigure(0, weight=1)
        self.preview = PreviewPanel(pane, self.state_store)
        self.preview.build()

        for section, tab in self.editor.sections.items():
            self.columns[section] = (tab.build_aside(pane) or self.preview, tab.build_actions(pane))

        return pane

    def key_label(self, key: str, *, shift: bool = False) -> str:
        return f"{'Command-' if self.aqua else 'Ctrl+'}{self.shift_label() if shift else ''}{key}"

    def shift_label(self) -> str:
        return "Shift-" if self.aqua else "Shift+"

    # macOS has the menus at the top of the screen, the others in the window's own header
    def _build_header(self) -> None:
        menubar = tk.Menu(self, tearoff=False) if self.aqua else None
        self.header = Header(self, menubar)
        self.header.build(self._list_favourites)
        self._file_menu()
        self._edit_menu()
        self._view_menu()
        self._presence_menu()

        # By this name macOS fills it with its own entries
        if self.aqua:
            self.header.menu("Window", name="window")

        self._help_menu()
        self.header.finish()

        if menubar is not None:
            self.configure(menu=menubar)

        self._bind_accelerators()

    def _file_menu(self) -> None:
        key = self.key_label
        file = self.header.menu("File")
        file.add_command(label="New", accelerator=key("N"), command=self.new)
        favourites = tk.Menu(file, tearoff=False)
        favourites.configure(postcommand=lambda: self._list_favourites(favourites))
        file.add_cascade(label="Open", menu=favourites)
        self.header.rule(file)
        file.add_command(label="Save", accelerator=key("S"), command=self.save)
        file.add_command(label="Save as...", accelerator=key("S", shift=True), command=self.save_as)
        file.add_command(label="Revert to saved...", command=self.revert)
        self.header.rule(file)
        file.add_command(label="Rename...", command=self.rename_current)
        file.add_command(label="Duplicate", command=lambda: self.duplicate(self.open_name))
        file.add_command(label="Delete", command=lambda: self.delete(self.open_name))
        self.header.rule(file)
        file.add_command(label="Import...", accelerator=key("O"), command=self.import_files)
        file.add_command(label="Export...", command=self.export_current)
        self.header.rule(file)

        settings = tk.Menu(file, tearoff=False, postcommand=self._read_settings)
        settings.add_checkbutton(
            label="Keep running in the tray when closed",
            variable=self.close_to_tray,
            command=lambda: self.set_close_to_tray(on=self.close_to_tray.get()),
        )
        settings.add_checkbutton(
            label="Start in the tray at login",
            variable=self.autostart,
            command=lambda: self.set_autostart(on=self.autostart.get()),
        )
        settings.add_checkbutton(
            label="Show the last presence at the start",
            variable=self.autoconnect,
            command=lambda: self.set_autoconnect(on=self.autoconnect.get()),
        )
        file.add_cascade(label="Settings", menu=settings)
        self.header.rule(file)

        # macOS puts Quit in the application menu and routes Command-Q to tk::mac::Quit
        if self.aqua:
            file.add_command(label="Close", accelerator=key("W"), command=self.close)
            self.createcommand("tk::mac::Quit", self.request_quit)
            # A click on the icon in the Dock
            self.createcommand("tk::mac::ReopenApplication", self.reveal)
        elif sys.platform == "win32":
            file.add_command(label="Exit", accelerator="Alt+F4", command=self.request_quit)
        else:
            file.add_command(label="Quit", accelerator=key("Q"), command=self.request_quit)

        file.configure(postcommand=lambda: self._ready(file))

    # What needs a saved favourite is only offered with one open
    def _ready(self, file: tk.Menu) -> None:
        saved, dirty = bool(self.open_name), self.state_store.dirty

        for label, ready in (
            ("Revert to saved...", saved and dirty),
            ("Rename...", saved),
            ("Duplicate", saved),
            ("Delete", saved),
            ("Export...", saved),
        ):
            file.entryconfigure(label, state="normal" if ready else "disabled")

    def _read_settings(self) -> None:
        close_to_tray, autostart, autoconnect = self.read_switches()
        self.close_to_tray.set(close_to_tray)
        self.autostart.set(autostart)
        self.autoconnect.set(autoconnect)

    def _edit_menu(self) -> None:
        edit = self.header.menu("Edit")
        edit.add_command(label="Undo", accelerator=self.key_label("Z"), command=self.undo)
        edit.add_command(
            label="Redo", accelerator=self.key_label("Z", shift=True), command=self.redo
        )

        def ready() -> None:
            history, deleted = self.state_store.history, self._deleted()
            edit.entryconfigure(
                0,
                label=f"Undo the deletion of {deleted.favourite.name}" if deleted else "Undo",
                state="normal" if deleted or history.at else "disabled",
            )
            last = history.at == len(history.steps) - 1
            edit.entryconfigure(1, state="disabled" if last else "normal")

        edit.configure(postcommand=ready)

    def _list_favourites(self, menu: tk.Menu) -> None:
        names = [item.favourite.name for item in self.favourites.items]
        self.opened.set(self.open_name)
        menu.delete(0, "end")

        for name in names[:LISTED]:
            menu.add_radiobutton(
                label=name,
                value=name,
                variable=self.opened,
                command=lambda name=name: self._open_other(name),
            )

        if not names:
            menu.add_command(label=NO_FAVOURITES, state="disabled")
        elif len(names) > LISTED:
            self.header.rule(menu)
            menu.add_command(
                label=f"All {len(names)} favourites", command=lambda: self.fold(folded=False)
            )

        self.header.dress(menu)

    # The open one again would only throw its changes away
    def _open_other(self, name: str) -> None:
        if name != self.open_name:
            self.load(name)

    def _view_menu(self) -> None:
        view = self.header.menu("View")
        view.add_checkbutton(
            label="Favourites",
            variable=self.folded,
            onvalue=False,
            offvalue=True,
            command=lambda: self.fold(folded=self.folded.get()),
            underline=0,
        )
        themes = tk.Menu(view, tearoff=False)

        for name in theme.THEMES:
            themes.add_radiobutton(
                label=name.title(),
                value=name,
                variable=self.theme_name,
                command=lambda: self.set_theme(self.theme_name.get()),
            )

        view.add_cascade(label="Theme", menu=themes, underline=0)
        view.add_command(label="Accent colour...", command=self.choose_accent, underline=0)
        view.add_checkbutton(
            label="Animations",
            variable=self.animated,
            command=lambda: self.set_animations(on=self.animated.get()),
            underline=1,
        )

    def _presence_menu(self) -> None:
        self.presence_menu = presence = self.header.menu("Presence")
        presence.add_command(label="Show", accelerator="F5", command=self.show_presence)
        stop = f"{self.shift_label()}F5"
        presence.add_command(label="Stop", accelerator=stop, command=self.stop_presence)

    def _help_menu(self) -> None:
        # The name gives the menu its search field on macOS
        support = self.header.menu("Help", name="help")

        # macOS puts an entry of its own at the top, named after the app
        if self.aqua:
            self.createcommand("tk::mac::ShowHelp", self.show_guide)
        else:
            support.add_command(label="User guide", accelerator="F1", command=self.show_guide)

        support.add_command(label="Quick guide", command=self.show_tour)
        support.add_command(label="Report a problem", command=lambda: self.browse(ISSUES_URL))
        self.header.rule(support)
        support.add_command(
            label="Support MattFor on Ko-fi", command=lambda: self.browse(SUPPORT_URL)
        )

    # On the window, not bind_all, so a key pressed in a dialog never runs a second action
    def _bind_accelerators(self) -> None:
        modifier = "Command" if self.aqua else "Control"
        keys: dict[str, Callable[[], object]] = {
            f"<{modifier}-n>": self.new,
            f"<{modifier}-s>": self.save,
            # Caps Lock turns the letter upper case without Shift
            f"<{modifier}-S>": self.save,
            f"<{modifier}-Shift-S>": self.save_as,
            f"<{modifier}-o>": self.import_files,
            f"<{modifier}-z>": self.undo,
            f"<{modifier}-Z>": self.undo,
            f"<{modifier}-Shift-Z>": self.redo,
            f"<{modifier}-y>": self.redo,
            "<F1>": self.show_guide,
            "<F5>": self.show_presence,
            "<Shift-F5>": self.stop_presence,
        }

        if self.aqua:
            keys[f"<{modifier}-w>"] = self.close
        elif sys.platform != "win32":
            keys[f"<{modifier}-q>"] = self.request_quit

        for sequence, action in keys.items():
            self.bind(sequence, lambda _, action=action: self._accelerator(action))

    # What the close button does, which the tray decides
    def close(self) -> None:
        self.tk.eval(self.protocol("WM_DELETE_WINDOW"))

    def _accelerator(self, action: Callable[[], object]) -> str:
        if not self.modal:
            action()

        return "break"

    @contextmanager
    def dialog(self) -> Iterator[None]:
        self.modal_depth += 1

        try:
            yield
        finally:
            self.modal_depth -= 1

    def show_section(self) -> None:
        selected = str(self.editor.notebook.select())

        for section, tab in self.editor.sections.items():
            if str(tab) == selected:
                self._show_column(section)
                self.preview.show(section)
                tab.scroll.settle()

        if self.tour is not None:
            self.tour.follow()

    def _show_column(self, section: Section) -> None:
        main, actions = self.columns[section]

        for child in self.preview_pane.grid_slaves():
            if child not in (main, actions):
                child.grid_remove()

        main.grid(row=0, column=0, sticky="nsew")

        if actions is not None:
            actions.grid(row=1, column=0, sticky="ew", pady=(8, 0))

    def browse(self, url: str) -> None:
        if not webbrowser.open(url):
            self.report(f"No browser opened, the address is {url}")

    def show_guide(self) -> None:
        if self.guide is None or not self.guide.winfo_exists():
            self.guide = Guide(self, self.browse)
            self.guide.build()

        self.guide.reveal()

    # The quick guide comes by itself once, when the window is first seen
    def greet(self) -> None:
        def seen() -> None:
            if not self.normal.guided:
                self.after(GREET_MS, self.show_tour)

        self.bind_class(WINDOW_TAG, "<Map>", lambda _: seen())

        if self.winfo_viewable():
            seen()

    def show_tour(self) -> None:
        presence = self.editor.sections[Section.RPC]

        if self.tour is not None or not isinstance(presence, RpcSection):
            return

        self.normal.guided = True
        self.editor.show(Section.RPC)
        presence.open_page("application")
        self.tour = Tour(self, self._stops(presence), self._tour_ended)
        self.tour.start()

    def _tour_ended(self) -> None:
        self.tour = None
        self.save_layout()

    def _stops(self, presence: RpcSection) -> list[Stop]:
        tabs = self.editor.notebook

        def names() -> tuple[int, int, int, int]:
            left, top = (
                tabs.winfo_rootx() - self.winfo_rootx(),
                tabs.winfo_rooty() - self.winfo_rooty(),
            )
            return left, top, left + tabs.span(len(tabs.tabs()) - 1)[1], top + tabs.bottom()

        return [
            Stop(
                TITLE,
                "The studio designs what a Discord profile shows: Rich Presence and widgets. "
                "These steps go through its window.",
            ),
            Stop(
                "Application",
                "A presence belongs to an application from the Discord Developer Portal. The "
                "Application ID on its page there is the client ID here.",
                lambda: presence.fields["client_id"],
            ),
            Stop(
                "Pages",
                "The icons open the name, the texts, the images, the party, the time and the "
                "buttons. A red ring marks a page that has something to fix.",
                lambda: presence.rail,
            ),
            Stop(
                "Tabs",
                "Presence is the activity under the name. Widgets are the cards on the profile. "
                "Account keeps the bot tokens and the sign-ins.",
                names,
            ),
            Stop(
                "Preview",
                "The cards follow every change. Nothing goes to Discord until it is sent.",
                lambda: self.preview,
            ),
            Stop(
                "Show and save",
                "Show presence sends the design to the Discord app on this computer. Save keeps it "
                "as a favourite.",
                lambda: self.status.buttons,
            ),
            Stop(
                "Favourites",
                "The saved designs are behind this edge. A click on it unfolds the list, and a "
                "click on a favourite opens it. Help > Quick guide shows these steps again.",
                lambda: self.side,
            ),
        ]

    def report(self, text: str, *, error: bool = False) -> None:
        self.status.set_message(text, error=error)

    def fail(self, error: Exception) -> None:
        self.report(describe(error), error=True)

    def refresh_title(self) -> None:
        current = self.state_store.current
        name = current.name or NEW_NAME
        dirty = self.state_store.dirty

        if self.aqua:
            # The dot in the close button is how macOS marks unsaved changes
            self.wm_attributes("-modified", dirty)
            self.title(f"{name} - {TITLE}")
        else:
            self.title(f"{'*' if dirty else ''}{name} - {TITLE}")

        self.header.show(name, dirty=dirty)

    # Empty while the open favourite was never saved
    @property
    def open_name(self) -> str:
        return self.state_store.current.name

    def list_favourites(self) -> None:
        try:
            favourites = self.controller.load_favourites()
        except StudioError as e:
            self.fail(e)
            return

        self.favourites.populate(favourites)
        self.strip.set_count(len(favourites))

    def confirm_discard(self) -> bool:
        if not self.state_store.dirty:
            return True

        name = self.state_store.current.name
        self.reveal()

        with self.dialog():
            answer = messagebox.askyesnocancel(
                "Unsaved changes",
                f"Save the changes to {name!r}?" if name else "Save the new favourite?",
                detail="Changes that are not saved are lost.",
                icon="warning",
                parent=self,
            )

        if answer is None:
            return False

        return self.save() if answer else True

    def load(self, favourite: Favourite | str) -> None:
        name = favourite if isinstance(favourite, str) else favourite.name

        if not self.confirm_discard():
            return

        try:
            self.controller.select(name)
        except StudioError as e:
            self.fail(e)
            self.list_favourites()
            return

        self.editor.read()
        self.favourites.select(name)
        self.report("")

    # Back to what is stored, which also brings in a change from elsewhere
    def revert(self) -> None:
        name = self.open_name

        with self.dialog():
            sure = messagebox.askyesno(
                "Revert to saved",
                f"Go back to the saved {name!r}?",
                detail="The changes since the last save are lost.",
                icon="warning",
                default="no",
                parent=self,
            )

        if not sure:
            return

        self.state_store.dirty = False
        self.load(name)
        self.report(f"Went back to the saved {name}")

    def new(self) -> None:
        if not self.confirm_discard():
            return

        self.controller.new()
        self.editor.read()
        self.favourites.select("")
        self.report("")

    # False when anything was not saved, so a question that asked for it can stop too
    def save(self) -> bool:
        name = None

        if not self.state_store.current.name:
            name = self._ask_name("Save favourite", "Name of the favourite")

            if name is None:
                return False

        while True:
            # After the name prompt, so a cancelled save leaves nothing marked unsaved, and again
            # after an overwrite, so a field left out keeps the value that is stored now
            left_out = self._write()
            edited = replace(self.state_store.current)

            try:
                saved = self.controller.save_current(name)
                break
            except FavouriteConflictError as e:
                if not self._confirm_overwrite(e):
                    self.fail(e)
                    return False

                self.controller.overwrite(e)
            except StudioError as e:
                self.fail(e)
                return False

        # Only when stored changes came in, rebuilding the fields loses the keyboard focus
        if differing(saved, edited):
            self.editor.read()

            for field, text in left_out.items():
                field.variable.set(text)

        self._report_saved(f"Saved {saved.name}", left_out)
        self.list_favourites()
        self.favourites.select(saved.name)
        return not left_out

    # The fields that saving leaves out, with their texts
    def _write(self) -> dict[LabelledField, str]:
        self.editor.write()
        presence = self.editor.sections[Section.RPC]

        if not isinstance(presence, RpcSection):
            return {}

        current = self.state_store.current
        current.presence, left_out = presence.to_save(self.state_store.loaded.presence)
        return left_out

    def _report_saved(self, text: str, left_out: Collection[LabelledField]) -> None:
        if not left_out:
            self.report(text)
            return

        # What was typed is still only in the form, so leaving it has to ask
        self.state_store.dirty = True
        labels = " and ".join(field.label for field in left_out)
        verbs = ("is", "was") if len(left_out) == 1 else ("are", "were")
        self.report(
            f"{text}, but {labels} {verbs[0]} not valid and {verbs[1]} not saved", error=True
        )

    def _confirm_overwrite(self, conflict: FavouriteConflictError) -> bool:
        parts = " and ".join(conflict.parts)
        self.reveal()

        with self.dialog():
            return messagebox.askyesno(
                "Favourite changed",
                f"Overwrite the stored {parts} of {conflict.stored.name!r}?",
                detail=f"The {parts} also changed outside this window. "
                "Choose No to keep both the stored version and the unsaved changes.",
                icon="warning",
                default="no",
                parent=self,
            )

    def save_as(self) -> None:
        current = self.state_store.current
        taken = self._names()
        initial = free_name(current.name, taken) if current.name else ""
        name = self._ask_name("Save as", "Name of the new favourite", initial, taken)

        if name is None:
            return

        left_out = self._write()

        try:
            self.controller.save_as(name)
        except StudioError as e:
            self.fail(e)
            return

        self._report_saved(f"Saved as {name}", left_out)
        self.list_favourites()
        self.favourites.select(name)

    # Another program removed it meanwhile, so its entry goes too
    def _gone(self, error: FavouriteNotFoundError) -> None:
        self.list_favourites()
        self.fail(error)

    def rename(self, name: str, new_name: str) -> bool:
        try:
            renamed = self.controller.rename(name, new_name)
        except FavouriteNotFoundError as e:
            self._gone(e)
            return True
        except StudioError as e:
            self.fail(e)
            return False

        self.report(f"Renamed {name} to {renamed}")
        self.list_favourites()
        return True

    def rename_current(self) -> None:
        name = self.open_name
        new = self._ask_name("Rename favourite", "New name", name, self._names() - {name})

        if new is not None and new != name:
            self.rename(name, new)

    def duplicate(self, name: str) -> None:
        try:
            copy = self.controller.duplicate(name)
        except FavouriteNotFoundError as e:
            self._gone(e)
            return
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Duplicated {name} as {copy.name}")
        self.list_favourites()
        self.favourites.set_cursor(self.favourites.find(copy.name), keyboard=True, preview=False)

    # The newest deletion, unless an edit came after it that can be undone first
    def _deleted(self) -> Deleted | None:
        deleted, history = self.controller.deleted, self.state_store.history

        if deleted is None or (history.at and history.changed > deleted.moment):
            return None

        return deleted

    def undo(self) -> None:
        deleted = self._deleted()

        if deleted is None:
            self._follow_edit(self.state_store.undo(), "undo")
            return

        try:
            name, opened = self.controller.undelete(deleted)
        except StudioError as e:
            self.fail(e)
            return

        if opened:
            self.editor.read()

        self.list_favourites()
        self.favourites.select(self.open_name)
        self.report(f"Brought back {name}")

    def redo(self) -> None:
        self._follow_edit(self.state_store.redo(), "redo")

    # Opens the tab of the change, so that it is seen
    def _follow_edit(self, changed: list[str], doing: str) -> None:
        if not changed:
            self.report(f"There is nothing to {doing}")
            return

        self.editor.read()
        self.editor.show(TAB_OF[changed[0]])
        self.report("")

    # Without a question, since undo brings it back
    def delete(self, name: str) -> None:
        try:
            cleared = self.controller.delete(name)
        except FavouriteNotFoundError as e:
            self._gone(e)
            return
        except StudioError as e:
            self.fail(e)
            return

        if cleared:
            self.editor.read()

        self.report(f"Deleted {name}, {self.key_label('Z')} brings it back")
        self.list_favourites()

    def import_files(self) -> None:
        with self.dialog():
            chosen = files.open_files(self, "Import favourites", IMPORTS)

        if not chosen:
            return

        try:
            names = self.controller.import_files(chosen)
        except StudioError as e:
            self.fail(e)
            return

        self.report(
            f"Imported {names[0]}" if len(names) == 1 else f"Imported {len(names)} favourites"
        )
        self.list_favourites()

    def export_current(self) -> None:
        try:
            name = self.controller.check_current("exporting")
        except StudioError as e:
            self.fail(e)
            return

        self.export(name)

    def export(self, name: str) -> None:
        with self.dialog():
            chosen = files.save_file(self, "Export favourite", f"{file_name(name)}.json", EXPORTS)

        if not chosen:
            return

        try:
            self.controller.export(name, chosen)
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Exported {name} to {chosen}")

    def show_presence(self) -> None:
        if self.presence_busy:
            self._announce(BUSY)
            return

        try:
            name = self.controller.check_current("showing")
        except StudioError as e:
            self._announce(describe(e), error=True)
            return

        self.report(f"Starting the presence of {name}")
        self._presence_task(lambda: self.controller.show(name), self._shown)

    # What a program can put on Discord: the presence and the widgets, when the favourite has them
    def use_profile(self) -> None:
        current = self.state_store.current
        widgets = self.editor.sections[Section.WIDGETS]

        if current.presence.client_id:
            self.show_presence()

        if current.widgets and isinstance(widgets, WidgetsSection):
            widgets.push()

    # At the start of the studio
    def resume_presence(self) -> None:
        self._presence_task(self.controller.resume, lambda r: None if r is None else self._shown(r))

    def stop_presence(self) -> None:
        if self.presence_busy:
            self._announce(BUSY)
            return

        self.stopping = True
        self._presence_task(self.controller.stop, self._stopped)

    def poll_presence(self) -> None:
        if self.poll_job is not None:
            self.after_cancel(self.poll_job)
            self.poll_job = None

        if self.controller.presence is None or self.polling:
            return

        self.polling = True
        asked = self.presence_tasks
        run_in_background(
            self,
            self.controller.presence_status,
            lambda result: self._polled(result, asked),
            "dps-status",
        )

    # Records maximised state before withdrawing, since a withdrawn window reports not zoomed
    def hide(self) -> None:
        if self.state() != "withdrawn":
            self.normal.maximised = self._maximised()

        self.withdraw()

    # Shows the window above everything, or the dialog that is in the way
    def reveal(self) -> None:
        hidden = self.state() == "withdrawn"

        if hidden or self.state() == "iconic":
            self.deiconify()

        if hidden and self.normal.maximised:
            self._maximise()

        self.lift()
        grab = self.grabbed()

        if grab:
            self.tk.call("raise", grab)
            self.tk.call("focus", "-force", grab)
        else:
            self.focus_force()

    # A second launch asked for this window; a dialog that is open answers first
    def handle_request(self, favourite: str | None) -> None:
        self.reveal()

        if self.modal:
            # Only the newest counts, earlier launches were replaced by it
            self.pending = (favourite,)
            self.after(PENDING_MS, self._take_pending)
            return

        if favourite:
            self.list_favourites()
            self.load(favourite)

    def request_quit(self) -> None:
        if self.modal:
            self.reveal()
            return

        account = self.editor.sections[Section.ACCOUNT]

        if isinstance(account, AccountSection) and not account.may_leave():
            return

        if not self.confirm_discard():
            return

        if self.draft_file is not None:
            self.draft_file.unlink(missing_ok=True)

        self.save_layout()
        self.on_quit()

    # Every timer goes with the window, one left behind would call a command that is gone
    def destroy(self) -> None:
        for job in self.tk.eval("after info").split():
            self.tk.call("after", "cancel", job)

        self.poll_job = self.fit_job = self.draft_job = None
        super().destroy()

    def set_theme(self, name: str) -> None:
        self._restyle(name, theme.accent(self))

    def set_accent(self, colour: str) -> None:
        self._restyle(theme.current(self), colour)

    def choose_accent(self) -> None:
        default = theme.palette(theme.current(self))["accent"]

        with self.dialog():
            dialog = AccentDialog(self, theme.accent(self), default, self.set_accent)
            dialog.build()
            dialog.show()

    # Closing keeps the studio in the tray, it starts at login, it shows the last presence
    def read_switches(self) -> tuple[bool, bool, bool]:
        try:
            settings = config.load()
            return settings.close_to_tray, login.registered(), settings.autoconnect
        except StudioError as e:
            self.fail(e)
            return False, False, False

    def set_autoconnect(self, *, on: bool) -> None:
        try:
            settings = config.load()
            settings.autoconnect = on
            config.save(settings)
        except ConfigError as e:
            self.fail(e)
            return

        shows = "shows the last presence" if on else "shows no presence"
        self.report(f"The studio {shows} at the start")

    def set_close_to_tray(self, *, on: bool) -> None:
        try:
            settings = config.load()
            settings.close_to_tray = on
            config.save(settings)
        except ConfigError as e:
            self.fail(e)
            return

        self.report(f"Closing the window {'keeps the studio in the tray' if on else 'quits'}")

    def set_autostart(self, *, on: bool) -> None:
        try:
            settings = config.load()
            settings.autostart = on
            login.apply(on, lambda: config.save(settings))
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"The studio {'starts in the tray' if on else 'does not start'} at login")

    def set_animations(self, *, on: bool) -> None:
        motion.enable(on=on)

        try:
            settings = config.load()
            settings.animations = on
            config.save(settings)
        except ConfigError as e:
            self.fail(e)
            return

        self.report(f"Animations are {'on' if on else 'off'}")

    def _restyle(self, name: str, accent: str) -> None:
        self.theme_name.set(theme.apply(self, name, accent))

        try:
            settings = config.load()
            settings.theme, settings.accent = theme.in_use(self)
            config.save(settings)
        except ConfigError as e:
            self.fail(e)

    def save_layout(self) -> None:
        if self.layout_file is None:
            return

        if self.state() != "withdrawn":
            self.normal.maximised = self._maximised()

        self.normal.folded = self.folded.get()
        self.normal.favourites, self.normal.preview = self.wanted
        layout.save(self.layout_file, self.normal)

    def _take_pending(self) -> None:
        if self.pending is None:
            return

        if self.modal:
            self.after(PENDING_MS, self._take_pending)
            return

        (favourite,), self.pending = self.pending, None
        self.handle_request(favourite)

    def _saved_theme(self) -> tuple[str, str]:
        try:
            settings = config.load()
        except ConfigError as e:
            log.warning("%s", e)
            return theme.DEFAULT, ""

        return settings.theme, settings.accent

    def _names(self) -> set[str]:
        try:
            return {favourite.name for favourite in self.controller.load_favourites()}
        except StudioError:
            return set()

    def _ask_name(
        self,
        title: str,
        prompt: str,
        initial: str = "",
        taken: set[str] | None = None,
    ) -> str | None:
        names = self._names() if taken is None else taken

        def check(text: str) -> str | None:
            if not text:
                return "a favourite needs a name"

            return f"a favourite named {text!r} already exists" if text in names else None

        with self.dialog():
            return ask_text(self, title, prompt, initial, check)

    def _presence_task[T](
        self, work: Callable[[], T], done: Callable[[T | Exception], None]
    ) -> None:
        self.presence_busy = True
        self._presence_controls()

        def finish(result: T | Exception) -> None:
            self.presence_busy = False
            self.presence_tasks += 1
            done(result)
            self._presence_controls()
            self.poll_presence()

        run_in_background(self, work, finish, "dps-presence")

    def _shown(self, result: Shown | Exception) -> None:
        if isinstance(result, Exception):
            self._announce(describe(result), error=True)
            return

        self.stopping = False
        self.presence_left = True
        self.presence_status = Status(result.name, connected=not result.warning)
        self._announce(result.warning or f"Showing {result.name}")

    def _stopped(self, result: str | Exception | None) -> None:
        if isinstance(result, Exception):
            self.stopping = False
            self._announce(describe(result), error=True)
            return

        self.presence_status = None
        self.presence_left = False

        if result is None:
            self.stopping = False
            self._announce("No presence is running")
        else:
            self._announce(f"Stopped {result}")

    def _polled(self, result: Status | Exception | None, asked: int) -> None:
        self.polling = False

        # The answer may be from before the last show or stop, so it is asked again
        if asked != self.presence_tasks:
            self.poll_presence()
            return

        if isinstance(result, Exception):
            log.warning("could not ask the presence for its status: %s", describe(result))
        else:
            self.presence_left = None
            previous, self.presence_status = self.presence_status, result

            if previous is not None and result is None and not self.stopping:
                self._lost(previous.name)

            if result is None:
                self.stopping = False

            self._presence_controls()

        self.poll_job = self.after(PRESENCE_POLL_MS, self.poll_presence)

    # Stopped by something else: the CLI, a crash, the user logging out
    def _lost(self, name: str) -> None:
        self._announce(f"The presence of {name} stopped")

    # Presence results can arrive, or the tray can ask, while the window is hidden or in the back
    def _announce(self, text: str, *, error: bool = False) -> None:
        self.report(text, error=error)

        # Only worth a notification when the window is not where the user is looking
        if self.notify is None or self._focused():
            return

        notify = self.notify
        shown = sentence(text)
        run_in_background(self, lambda: notify(TITLE, shown), lambda _: None, "dps-notify")

    def _focused(self) -> bool:
        try:
            return self.focus_displayof() is not None
        except KeyError:
            # Python 3.12 cannot name a window Tcl made: an open dropdown, a Tk dialog
            return True

    def _presence_controls(self) -> None:
        available = self.controller.presence is not None
        status = self.presence_status
        idle = available and not self.presence_busy
        running = status is not None

        if not available:
            text = ""
        elif status is None:
            text = "No presence running"
        else:
            link = "connected to Discord" if status.connected else "waiting for Discord"
            text = f"Showing {status.name}, {link}"

        self.status.set_presence(text, connected=bool(status and status.connected))
        self.show_button.state(["!disabled" if idle else "disabled"])
        self.stop_button.state(["!disabled" if idle and running else "disabled"])
        self.presence_menu.entryconfigure(0, state="normal" if idle else "disabled")
        self.presence_menu.entryconfigure(1, state="normal" if idle and running else "disabled")

    def restore_layout(self) -> None:
        self.update_idletasks()
        preview_min = max(layout.PREVIEW_MIN_WIDTH, self.preview_pane.winfo_reqwidth())
        self.minimums = (layout.FAVOURITES_MIN_WIDTH, layout.EDITOR_MIN_WIDTH, preview_min)
        minimum = (layout.min_width(self.minimums, self.sash_width()), layout.MIN_HEIGHT)
        self.minsize(*minimum)

        saved = WindowLayout() if self.layout_file is None else layout.load(self.layout_file)
        screen = (self.winfo_screenwidth(), self.winfo_screenheight())
        self.wanted = (saved.favourites, saved.preview or preview_min)
        self.normal = saved
        self.fold(folded=saved.folded)
        self.sliding.finish()
        self.geometry(saved.geometry(screen, minimum, self._monitors()))

        if saved.maximised:
            self.update_idletasks()
            self._maximise()

        tags = self.paned.bindtags()
        # After the class binding, so a drag is clamped once ttk has moved the sash
        self.paned.bindtags((*tags[:2], SASH_TAG, *tags[2:]))
        self.bind_class(SASH_TAG, "<B1-Motion>", lambda _: self._clamp())
        self.bind_class(SASH_TAG, "<ButtonRelease-1>", lambda _: self._dropped())
        self.paned.bind("<Configure>", lambda _: self._schedule_fit(), add="+")
        self.bindtags((WINDOW_TAG, *self.bindtags()))
        self.bind_class(WINDOW_TAG, "<Configure>", self._moved)

    def sash_width(self) -> int:
        return int(ttk.Style(self).lookup("Sash", "sashthickness") or layout.SASH)

    def _schedule_fit(self) -> None:
        if self.fit_job is None:
            self.fit_job = self.after_idle(self.fit_panes)

    def fit_panes(self) -> None:
        self.fit_job = None
        total = self.paned.winfo_width()

        if total <= 1:
            return

        shut, opened = (self._widths(total, folded=folded) for folded in (True, False))
        favourites, preview = (
            round(between(a, b, self.unfolded)) for a, b in zip(shut, opened, strict=True)
        )
        self._place(favourites, total - preview - self.sash_width())

        if self.tour is not None:
            self.tour.follow()

    # Of the favourites and the preview
    def _widths(self, total: int, *, folded: bool) -> tuple[int, int]:
        wanted, minimums = self.wanted, self.minimums

        if folded:
            wanted = (layout.FOLDED_WIDTH, wanted[1])
            minimums = (layout.FOLDED_WIDTH, *minimums[1:])

        return layout.fit(total, *wanted, minimums, self.sash_width())

    def _clamp(self) -> None:
        self.sliding.finish()
        total = self.paned.winfo_width()
        positions = first, second = (self.paned.sashpos(0), self.paned.sashpos(1))
        minimums = self.minimums

        if self.folded.get():
            # Pulled out by its border
            if first >= layout.FAVOURITES_MIN_WIDTH:
                self.fold(folded=False)
                self.sliding.finish()
                return

            first = layout.FOLDED_WIDTH
            minimums = (first, *minimums[1:])

        clamped = layout.clamp(total, (first, second), minimums, self.sash_width())

        if clamped != positions:
            self._place(*clamped)

    def _dropped(self) -> None:
        self._clamp()
        total = self.paned.winfo_width()
        favourites = self.wanted[0] if self.folded.get() else self.paned.sashpos(0)
        self.wanted = (favourites, total - self.paned.sashpos(1) - self.sash_width())

    def _place(self, first: int, second: int) -> None:
        # A sash cannot pass its neighbour, so the second goes first, then again after the first
        self.paned.sashpos(1, second)
        self.paned.sashpos(0, first)
        self.paned.sashpos(1, second)

    def _monitors(self) -> list[layout.Rect]:
        rects = monitors.connected()

        if rects:
            return rects

        return [(0, 0, self.winfo_screenwidth(), self.winfo_screenheight())]

    def _moved(self, _: "tk.Event[tk.Misc]") -> None:
        if self.state() == "withdrawn":
            return

        maximised = self._maximised()
        self.normal.maximised = maximised

        if maximised or self.state() != "normal":
            return

        # Tk writes a negative offset as +-N
        match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.geometry())

        if match is not None:
            width, height, x, y = map(int, match.groups())
            self.normal.width, self.normal.height, self.normal.x, self.normal.y = (
                width,
                height,
                x,
                y,
            )

    def _maximised(self) -> bool:
        if self.tk.call("tk", "windowingsystem") == "x11":
            return bool(self.wm_attributes("-zoomed"))

        return self.state() == "zoomed"

    def _maximise(self) -> None:
        if self.tk.call("tk", "windowingsystem") == "x11":
            self.wm_attributes("-zoomed", 1)
        else:
            self.state("zoomed")


# The same guarded launch as dps gui: one window, the tray, a hand-off to a running one
def run() -> None:
    # By name, the launcher imports this module and a plain import would form a cycle
    launcher = importlib.import_module("discord_profile_studio.cli.commands.gui")
    launcher.app(args=sys.argv[1:], prog_name="discord-profile-studio-gui")
