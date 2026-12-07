import importlib
import re
import shutil
import subprocess
import sys
import tkinter as tk
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import ConfigError, StudioError
from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.gui import layout, theme
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.prompt import ask_text
from discord_profile_studio.gui.components.status_bar import StatusBar
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.controller import StudioController
from discord_profile_studio.gui.editor.panel import EditorPanel
from discord_profile_studio.gui.favourites.panel import FavouritesPanel
from discord_profile_studio.gui.layout import WindowLayout
from discord_profile_studio.gui.preview.panel import PreviewPanel
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.rpc.background import Shown, Status
from discord_profile_studio.storage.document import free_name
from discord_profile_studio.storage.repository import FavouriteRepository

TITLE = "Discord Profile Studio"
NEW_NAME = "New favourite"
PRESENCE_POLL_MS = 3000
# How often a request from a second launch checks whether the dialog in its way has closed
PENDING_MS = 200
SASH_TAG = "DpsSash"
UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]+')

type Notify = Callable[[str, str], bool]

log = get(__name__)


def file_name(name: str) -> str:
    return UNSAFE.sub("_", name).strip(" .") or "favourite"


def describe(error: Exception) -> str:
    return str(error) if isinstance(error, StudioError) else f"Unexpected error: {error!r}"


XRANDR_MONITOR = re.compile(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)")
MACOS_MAX_DISPLAYS = 32


def parse_xrandr_monitors(output: str) -> list[layout.Rect]:
    rects: list[layout.Rect] = []

    for match in XRANDR_MONITOR.finditer(output):
        width, height, x, y = map(int, match.groups())
        rects.append((x, y, x + width, y + height))

    return rects


def _x11_monitors() -> list[layout.Rect]:
    xrandr = shutil.which("xrandr")

    if xrandr is None:
        return []

    try:
        result = subprocess.run(  # noqa: S603
            [xrandr, "--listmonitors"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    return parse_xrandr_monitors(result.stdout) if result.returncode == 0 else []


def _macos_monitors() -> list[layout.Rect]:
    if sys.platform != "darwin":
        return []

    import ctypes  # noqa: PLC0415

    class CGPoint(ctypes.Structure):
        _fields_ = (("x", ctypes.c_double), ("y", ctypes.c_double))

    class CGSize(ctypes.Structure):
        _fields_ = (("width", ctypes.c_double), ("height", ctypes.c_double))

    class CGRect(ctypes.Structure):
        _fields_ = (("origin", CGPoint), ("size", CGSize))

    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    except OSError:
        return []

    displays = (ctypes.c_uint32 * MACOS_MAX_DISPLAYS)()
    count = ctypes.c_uint32(0)
    get_list = cg.CGGetActiveDisplayList
    get_list.argtypes = [
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
    ]
    get_list.restype = ctypes.c_int32

    if get_list(MACOS_MAX_DISPLAYS, displays, ctypes.byref(count)) != 0:
        return []

    bounds = cg.CGDisplayBounds
    bounds.argtypes = [ctypes.c_uint32]
    bounds.restype = CGRect

    rects: list[layout.Rect] = []

    for index in range(count.value):
        rect = bounds(displays[index])
        left, top = int(rect.origin.x), int(rect.origin.y)
        rects.append((left, top, left + int(rect.size.width), top + int(rect.size.height)))

    return rects


def _windows_monitors() -> list[layout.Rect]:
    if sys.platform != "win32":
        return []

    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    rects: list[layout.Rect] = []
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def collect(_monitor: object, _hdc: object, rect: Any, _data: object) -> bool:
        area = rect.contents
        rects.append((int(area.left), int(area.top), int(area.right), int(area.bottom)))
        return True

    enum_monitors = ctypes.windll.user32.EnumDisplayMonitors
    enum_monitors.argtypes = [wintypes.HDC, ctypes.c_void_p, callback_type, wintypes.LPARAM]
    enum_monitors.restype = wintypes.BOOL
    enum_monitors(None, None, callback_type(collect), 0)
    return rects


class Application(tk.Tk):
    paned: ttk.PanedWindow
    favourites: FavouritesPanel
    editor: EditorPanel
    preview: PreviewPanel
    menubar: tk.Menu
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
        notify: Notify | None = None,
    ) -> None:
        super().__init__()
        self.state_store = state or AppState()
        self.controller = controller or StudioController(
            self.state_store, FavouriteRepository(favourites_file())
        )
        self.layout_file = layout_file
        self.notify: Notify | None = notify
        self.status = StatusBar(self)
        self.theme_name = tk.StringVar(value=theme.DEFAULT)
        self.aqua = self.tk.call("tk", "windowingsystem") == "aqua"
        self.modal_depth = 0
        # A one-item tuple, since a request without a favourite is still a request
        self.pending: tuple[str | None] | None = None
        self.on_quit: Callable[[], None] = self.destroy
        self.presence_status: Status | None = None
        self.presence_busy = False
        self.polling = False
        self.poll_job: str | None = None
        self.stopping = False
        self.wanted = (layout.FAVOURITES_WIDTH, layout.PREVIEW_MIN_WIDTH)
        self.minimums: layout.Minimums = (
            layout.FAVOURITES_MIN_WIDTH,
            layout.EDITOR_MIN_WIDTH,
            layout.PREVIEW_MIN_WIDTH,
        )
        self.normal = WindowLayout()
        self.fit_job: str | None = None

    @property
    def message(self) -> tk.StringVar:
        return self.status.message

    # Our own dialogs count through dialog(), anyone else's through the grab it holds
    @property
    def modal(self) -> bool:
        return self.modal_depth > 0 or bool(self.grabbed())

    # The window holding a grab, Tk's own dialogs included, which tkinter cannot name
    def grabbed(self) -> str:
        windows = self.tk.splitlist(self.tk.call("grab", "current"))
        return str(windows[0]) if windows else ""

    def build(self) -> None:
        self.theme_name.set(theme.apply(self, self._saved_theme()))
        self._build_menus()
        self.status.build()
        self.status.pack(side="bottom", fill="x")

        self.paned = ttk.PanedWindow(self, orient="horizontal")
        self.paned.pack(fill="both", expand=True, padx=layout.PADDING, pady=layout.PADDING)

        self.favourites = FavouritesPanel(self.paned, self.state_store, self)
        self.favourites.build()
        new = ttk.Button(self.favourites.header, text="New", style="Toolbutton", command=self.new)
        new.pack(side="right")
        Tooltip(new, f"Start a blank favourite ({self._label('N')})")
        self.paned.add(self.favourites, weight=0)

        self.paned.add(self._build_editor(), weight=1)
        self.preview_pane = self._build_preview()
        self.paned.add(self.preview_pane, weight=0)
        # The preview scrolls to what the selected editor tab edits
        self.editor.notebook.bind("<<NotebookTabChanged>>", lambda _: self.show_section(), add="+")
        self.show_section()

        self.state_store.watch(self.refresh_title)
        self._restore_layout()
        self.refresh_title()
        self.list_favourites()
        self._presence_controls()
        self.protocol("WM_DELETE_WINDOW", self.request_quit)
        self.after_idle(self.poll_presence)

    def _build_editor(self) -> ttk.Frame:
        pane = ttk.Frame(self.paned)
        footer = ttk.Frame(pane)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(footer, text="Save", style="Accent.TButton", command=self.save).pack(
            side="right"
        )
        ttk.Button(footer, text="Save as...", command=self.save_as).pack(side="right", padx=(0, 8))

        self.editor = EditorPanel(pane, self.state_store)
        self.editor.build()
        self.editor.pack(fill="both", expand=True)
        return pane

    def _build_preview(self) -> ttk.Frame:
        pane = ttk.Frame(self.paned)
        footer = ttk.Frame(pane)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        self.stop_button = ttk.Button(footer, text="Stop", command=self.stop_presence)
        self.stop_button.pack(side="right")
        self.show_button = ttk.Button(footer, text="Show presence", command=self.show_presence)
        self.show_button.pack(side="right", padx=(0, 8))
        Tooltip(
            self.show_button,
            "Show the loaded favourite's Rich Presence on your Discord profile (F5)",
        )
        Tooltip(
            self.stop_button, f"Stop the presence running in the background ({self._shift()}F5)"
        )

        # ponytail: the presence card draws inside the preview once it is built
        self.preview = PreviewPanel(pane, self.state_store)
        self.preview.build()
        self.preview.pack(fill="both", expand=True)
        return pane

    def _label(self, key: str, *, shift: bool = False) -> str:
        return f"{'Command-' if self.aqua else 'Ctrl+'}{self._shift() if shift else ''}{key}"

    def _shift(self) -> str:
        return "Shift-" if self.aqua else "Shift+"

    def _build_menus(self) -> None:
        self.menubar = tk.Menu(self, tearoff=False)
        file = tk.Menu(self.menubar, tearoff=False)
        file.add_command(label="New", accelerator=self._label("N"), command=self.new)
        file.add_command(label="Save", accelerator=self._label("S"), command=self.save)
        file.add_command(
            label="Save as...", accelerator=self._label("S", shift=True), command=self.save_as
        )
        file.add_separator()
        file.add_command(
            label="Import CustomRP...", accelerator=self._label("O"), command=self.import_customrp
        )
        file.add_command(label="Export...", command=self.export_current)

        # macOS puts Quit in the application menu and routes Command-Q to tk::mac::Quit
        if self.aqua:
            self.createcommand("tk::mac::Quit", self.request_quit)
        elif sys.platform == "win32":
            file.add_separator()
            file.add_command(label="Exit", accelerator="Alt+F4", command=self.request_quit)
        else:
            file.add_separator()
            file.add_command(label="Quit", accelerator=self._label("Q"), command=self.request_quit)

        self.menubar.add_cascade(label="File", menu=file, underline=0)

        view = tk.Menu(self.menubar, tearoff=False)
        themes = tk.Menu(view, tearoff=False)

        for name in theme.THEMES:
            themes.add_radiobutton(
                label=name.title(),
                value=name,
                variable=self.theme_name,
                command=lambda: self.set_theme(self.theme_name.get()),
            )

        view.add_cascade(label="Theme", menu=themes, underline=0)
        self.menubar.add_cascade(label="View", menu=view, underline=0)

        self.presence_menu = tk.Menu(self.menubar, tearoff=False)
        self.presence_menu.add_command(label="Show", accelerator="F5", command=self.show_presence)
        self.presence_menu.add_command(
            label="Stop", accelerator=f"{self._shift()}F5", command=self.stop_presence
        )
        self.menubar.add_cascade(label="Presence", menu=self.presence_menu, underline=0)
        self.configure(menu=self.menubar)
        self._bind_accelerators()

    # On the window, not bind_all, so a key pressed in a dialog never runs a second action
    def _bind_accelerators(self) -> None:
        modifier = "Command" if self.aqua else "Control"
        keys: dict[str, Callable[[], object]] = {
            f"<{modifier}-n>": self.new,
            f"<{modifier}-s>": self.save,
            # Caps Lock turns the letter upper case without Shift
            f"<{modifier}-S>": self.save,
            f"<{modifier}-Shift-S>": self.save_as,
            f"<{modifier}-o>": self.import_customrp,
            "<F5>": self.show_presence,
            "<Shift-F5>": self.stop_presence,
        }

        if not self.aqua and sys.platform != "win32":
            keys[f"<{modifier}-q>"] = self.request_quit

        for sequence, action in keys.items():
            self.bind(sequence, lambda _, action=action: self._accelerator(action))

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
                self.preview.show(section)

    def report(self, text: str, *, error: bool = False) -> None:
        self.status.set_message(text, error=error)

    def fail(self, error: Exception) -> None:
        if not isinstance(error, StudioError):
            log.error("unexpected error", exc_info=error)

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

    def list_favourites(self) -> None:
        try:
            favourites = self.controller.load_favourites()
        except StudioError as e:
            self.fail(e)
            return

        self.favourites.populate(favourites)

    def confirm_discard(self) -> bool:
        if not self.state_store.dirty:
            return True

        name = self.state_store.current.name
        self.reveal()

        with self.dialog():
            answer = messagebox.askyesnocancel(
                "Unsaved changes",
                f"Save the changes to {name!r}?" if name else "Save the new favourite?",
                detail="Your changes are lost if you don't save them.",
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

    def new(self) -> None:
        if not self.confirm_discard():
            return

        self.controller.new()
        self.editor.read()
        self.favourites.select("")
        self.report("")

    # False when nothing was saved, so a question that asked for it can stop too
    def save(self) -> bool:
        name = None

        if not self.state_store.current.name:
            name = self._ask_name("Save favourite", "Name of the favourite")

            if name is None:
                return False

        # After the name prompt, so a cancelled save leaves nothing marked unsaved
        self.editor.write()

        try:
            saved = self.controller.save_current(name)
        except StudioError as e:
            self.fail(e)
            return False

        self.report(f"Saved {saved.name}")
        self.list_favourites()
        self.favourites.select(saved.name)
        return True

    def save_as(self) -> None:
        current = self.state_store.current
        taken = self._names()
        initial = free_name(current.name, taken) if current.name else ""
        name = self._ask_name("Save as", "Name of the new favourite", initial, taken)

        if name is None:
            return

        self.editor.write()

        try:
            self.controller.save_as(name)
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Saved as {name}")
        self.list_favourites()
        self.favourites.select(name)

    def rename(self, name: str, new_name: str) -> bool:
        try:
            renamed = self.controller.rename(name, new_name)
        except StudioError as e:
            self.fail(e)
            return False

        self.report(f"Renamed {name} to {renamed}")
        self.list_favourites()
        return True

    def duplicate(self, name: str) -> None:
        try:
            copy = self.controller.duplicate(name)
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Duplicated {name} as {copy.name}")
        self.list_favourites()
        self.favourites.set_cursor(self.favourites.find(copy.name), keyboard=True, preview=False)

    def delete(self, name: str) -> None:
        loaded = self.state_store.current.name == name
        detail = "This cannot be undone."

        if loaded and self.state_store.dirty:
            detail += " Its unsaved changes are lost too."

        with self.dialog():
            sure = messagebox.askyesno(
                "Delete favourite",
                f"Delete {name!r}?",
                detail=detail,
                icon="warning",
                default="no",
                parent=self,
            )

        if not sure:
            return

        try:
            cleared = self.controller.delete(name)
        except StudioError as e:
            self.fail(e)
            return

        if cleared:
            self.editor.read()

        self.report(f"Deleted {name}")
        self.list_favourites()

    def import_customrp(self) -> None:
        with self.dialog():
            chosen = filedialog.askopenfilenames(
                parent=self,
                title="Import CustomRP presets",
                filetypes=[
                    ("CustomRP presets", "*.crp"),
                    ("CustomRP settings", "*.config"),
                    ("All files", "*"),
                ],
            )

        if not chosen:
            return

        try:
            names = self.controller.import_customrp([Path(path) for path in chosen])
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
            chosen = filedialog.asksaveasfilename(
                parent=self,
                title="Export favourite",
                initialfile=f"{file_name(name)}.json",
                defaultextension=".json",
                filetypes=[("Favourites", "*.json"), ("All files", "*")],
            )

        if not chosen:
            return

        try:
            self.controller.export(name, Path(chosen))
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Exported {name} to {chosen}")

    def show_presence(self) -> None:
        if self.presence_busy:
            return

        try:
            name = self.controller.check_current("showing")
        except StudioError as e:
            self.fail(e)
            return

        self.report(f"Starting the presence of {name}")
        self._presence_task(lambda: self.controller.show(name), self._shown)

    def stop_presence(self) -> None:
        if self.presence_busy:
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
        run_in_background(self, self.controller.presence_status, self._polled, "dps-status")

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

        if not self.confirm_discard():
            return

        self.save_layout()
        self.on_quit()

    def set_theme(self, name: str) -> None:
        applied = theme.apply(self, name)
        self.theme_name.set(applied)

        try:
            settings = config.load()
            settings.theme = applied
            config.save(settings)
        except ConfigError as e:
            self.fail(e)

    def save_layout(self) -> None:
        if self.layout_file is None:
            return

        if self.state() != "withdrawn":
            self.normal.maximised = self._maximised()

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

    def _saved_theme(self) -> str:
        try:
            return config.load().theme
        except ConfigError as e:
            log.warning("%s", e)
            return theme.DEFAULT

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
            done(result)
            self._presence_controls()
            self.poll_presence()

        run_in_background(self, work, finish, "dps-presence")

    def _shown(self, result: Shown | Exception) -> None:
        if isinstance(result, Exception):
            self.fail(result)
        elif result.warning:
            self.report(result.warning)
        else:
            self.report(f"Showing {result.name}")

    def _stopped(self, result: str | Exception | None) -> None:
        if isinstance(result, Exception):
            self.stopping = False
            self.fail(result)
        elif result is None:
            self.stopping = False
            self.report("No presence is running")
        else:
            self.report(f"Stopped {result}")

    def _polled(self, result: Status | Exception | None) -> None:
        self.polling = False

        if isinstance(result, Exception):
            log.warning("could not ask the presence for its status: %s", describe(result))
            result = None

        previous, self.presence_status = self.presence_status, result

        if previous is not None and result is None and not self.stopping:
            self._lost(previous.name)

        if result is None:
            self.stopping = False

        self._presence_controls()
        self.poll_job = self.after(PRESENCE_POLL_MS, self.poll_presence)

    # Stopped by something else: the CLI, a crash, the user logging out
    def _lost(self, name: str) -> None:
        text = f"The presence of {name} stopped"
        self.report(text)

        # Only worth a notification when the window is not where the user is looking
        if self.notify is None or self.focus_displayof() is not None:
            return

        notify = self.notify
        run_in_background(self, lambda: notify(TITLE, text), lambda _: None, "dps-notify")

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

    def _restore_layout(self) -> None:
        self.update_idletasks()
        preview_min = max(layout.PREVIEW_MIN_WIDTH, self.preview_pane.winfo_reqwidth())
        self.minimums = (layout.FAVOURITES_MIN_WIDTH, layout.EDITOR_MIN_WIDTH, preview_min)
        minimum = (layout.min_width(self.minimums, self.sash_width()), layout.MIN_HEIGHT)
        self.minsize(*minimum)

        saved = WindowLayout() if self.layout_file is None else layout.load(self.layout_file)
        screen = (self.winfo_screenwidth(), self.winfo_screenheight())
        self.wanted = (saved.favourites, saved.preview or preview_min)
        self.normal = saved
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
        self.bind("<Configure>", self._moved, add="+")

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

        sash = self.sash_width()
        favourites, preview = layout.fit(total, *self.wanted, self.minimums, sash)
        self._place(favourites, total - preview - sash)

    def _clamp(self) -> None:
        total = self.paned.winfo_width()
        positions = (self.paned.sashpos(0), self.paned.sashpos(1))
        clamped = layout.clamp(total, positions, self.minimums, self.sash_width())

        if clamped != positions:
            self._place(*clamped)

    def _dropped(self) -> None:
        self._clamp()
        total = self.paned.winfo_width()
        self.wanted = (self.paned.sashpos(0), total - self.paned.sashpos(1) - self.sash_width())

    def _place(self, first: int, second: int) -> None:
        # A sash cannot pass its neighbour, so the second goes first, then again after the first
        self.paned.sashpos(1, second)
        self.paned.sashpos(0, first)
        self.paned.sashpos(1, second)

    def _monitors(self) -> list[layout.Rect]:
        rects: list[layout.Rect] = []

        if sys.platform == "win32":
            rects = _windows_monitors()
        elif sys.platform == "darwin":
            rects = _macos_monitors()
        elif str(self.tk.call("tk", "windowingsystem")) == "x11":
            rects = _x11_monitors()

        if rects:
            return rects

        return [(0, 0, self.winfo_screenwidth(), self.winfo_screenheight())]

    def _moved(self, event: "tk.Event[tk.Misc]") -> None:
        if event.widget is not self or self.state() == "withdrawn":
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
    launcher.app(args=[], prog_name="discord-profile-studio-gui")
