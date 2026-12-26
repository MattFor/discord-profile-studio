import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import override

from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core.exceptions import StudioError, TokenNotFoundError, WidgetError
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.rail import Rail, RailItem
from discord_profile_studio.gui.components.rail_form import RailForm
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledEntry,
    Placing,
)
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.editor.widget_design import DesignForm
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.models.widget import Surface, Widget, WidgetField
from discord_profile_studio.widgets.api import (
    UNSENDABLE,
    Application,
    WidgetApi,
    authorize_url,
    check_ready,
    portal_url,
    push_all,
    token_account,
)
from discord_profile_studio.widgets.config import WidgetConfig, read_file, to_surfaces
from discord_profile_studio.widgets.spec import (
    fit,
    fits,
    is_application_id,
    layout,
    problem,
    problems,
)

# Longer messages, e.g. a push refused for many values, end in "and N more"
STATUS_LINES = 4
TITLE_CHARS = 28
PANEL: Placing = {"stacked": True, "surface": "Panel"}
PAGE_PADDING = (20, 18)
BUTTON_GAP = 8
# Rail key of the page that adds a widget, the others are the paths of their frames
ADD = "add"
EMPTY = "This favourite has no widgets yet. Add widget puts the first one here."
ADD_HINT = (
    "Use the ID of a Developer Portal app. Add widget takes the fields of its widget from "
    "Discord, Design new makes a widget here, and a file holds the widget config or the sample "
    "data that the portal copies. Find credentials on the Account tab takes the bot token."
)
NO_ID = "Enter the numeric ID of the widget's application"
NO_DATA = "The widget shows no user data, there is nothing to fill in"
REFUSED = "Discord rejected the request: 401"
UNUSABLE = "That is not a bot token, it has a space or an invisible or non-English character"
DRAFT = "Its widget config is a draft, only the app's developers can see it"
RELOADED = "Another favourite was loaded meanwhile, "


@dataclass(slots=True)
class Card:
    # Application, name and field layout; the values live in the entries
    widget: Widget
    frame: ttk.Frame
    entries: dict[str, LabelledEntry]
    refresh: ttk.Button
    pull: ttk.Button
    up: ttk.Button
    down: ttk.Button
    design: ttk.Button
    send: ttk.Button
    publish: ttk.Button
    replace: ttk.Button
    forget: ttk.Button
    remove: ttk.Button

    def item(self) -> RailItem:
        count = len(self.entries)
        wrong = sum(bool(entry.problem.get()) for entry in self.entries.values())
        values = f"{wrong or count} value{'' if (wrong or count) == 1 else 's'}"
        summary = f"{values} to fix" if wrong else values if count else "Nothing to fill in"

        return RailItem(str(self.frame), self.widget.name or "Widget", summary, problem=wrong > 0)

    def model(self) -> Widget:
        fields = [
            replace(field, value=self.entries[field.name].variable.get())
            for field in self.widget.fields
        ]

        return replace(self.widget, fields=fields)


# Studio errors are worded for users and scrubbed where they quote Discord, others may hold anything
def _describe(error: Exception) -> str:
    if isinstance(error, StudioError):
        return str(error)

    return unexpected(error)


def _refused(error: Exception) -> bool:
    return isinstance(error, WidgetError) and str(error).startswith((REFUSED, UNSENDABLE))


# Every task starts with one of these two calls, so a revoked token is always caught here
class _StoredApi(WidgetApi):
    def __init__(self, token: Token, application_id: str) -> None:
        super().__init__(token)
        self.application_id: str = application_id

    @override
    def application(self) -> Application:
        with self._explained():
            return super().application()

    # Behind config too
    @override
    def found(self, application_id: str) -> WidgetConfig | None:
        with self._explained():
            return super().found(application_id)

    @contextmanager
    def _explained(self) -> Iterator[None]:
        try:
            yield
        except WidgetError as e:
            if not _refused(e):
                raise

            msg = (
                f"Discord does not accept the bot token of application {self.application_id}, "
                "store a new one with Replace bot token"
            )
            raise WidgetError(msg) from e


def _api(store: TokenStore, application_id: str) -> WidgetApi:
    token = _stored(store, application_id)

    if token is None:
        msg = f"no bot token for application {application_id}, store one with Replace bot token"
        raise WidgetError(msg)

    return _StoredApi(token, application_id)


# What changed besides the fields: values still to type, and values the widget has no place for
def _changes(known: list[WidgetField], widget: Widget) -> str:
    wanted = layout(widget.fields)
    missing = len(problems(widget.fields, wanted))
    dropped = sum(bool(field.value.strip()) and not fits(field, wanted) for field in known)

    return (f", {missing} value(s) to fill in" if missing else "") + (
        f", dropped {dropped} value(s) the widget no longer shows" if dropped else ""
    )


def _title(widget: Widget) -> str:
    name = widget.name or "Widget"

    if len(name) > TITLE_CHARS:
        name = name[: TITLE_CHARS - 1].rstrip() + "…"

    return f"{name} ({widget.application_id})"


def _sentence(text: str | None) -> str | None:
    return text[:1].upper() + text[1:] if text else None


def _stored(store: TokenStore, application_id: str) -> Token | None:
    try:
        return store.get(token_account(application_id))
    except TokenNotFoundError:
        return None


def _enable(control: ttk.Button, *, enabled: bool) -> None:
    control.state(["!disabled" if enabled else "disabled"])


# The window's keyboard focus, held while the app is in the background too
def _focused(widget: tk.Misc) -> bool:
    return str(widget.tk.call("focus", "-lastfor", widget)) == str(widget)


# width=1 on wrapping labels: one that asks for its wrapped width feeds back into the layout
def _wrapping(label: ttk.Label) -> ttk.Label:
    label.configure(justify="left", width=1)
    label.bind(
        "<Configure>",
        lambda event: label.configure(wraplength=max(event.width - LABEL_EDGES, NOTE_MIN_WRAP)),
    )
    return label


# Buttons side by side, those that do not fit go to the next line
def _flow(row: ttk.Frame, buttons: list[ttk.Button], *, last_right: bool = False) -> None:
    def arrange(width: int) -> None:
        x = y = 0

        for button in buttons:
            wanted = button.winfo_reqwidth()

            if x and x + wanted > width:
                x = 0
                y += button.winfo_reqheight() + BUTTON_GAP

            if last_right and button is buttons[-1]:
                x = max(x, width - wanted)

            button.place(x=x, y=y)
            x += wanted + BUTTON_GAP

        row.configure(height=y + buttons[-1].winfo_reqheight())

    arrange(row.winfo_width())
    row.bind("<Configure>", lambda event: arrange(event.width))


class WidgetsSection(EditorSection):
    section: Section = Section.WIDGETS
    cards: list[Card]
    # The widget on show, None on the page that adds one
    opened: Card | None
    # Runs with the index of the widget on show, or None, whenever it may have changed
    on_selected: Callable[[int | None], None]
    busy: bool
    rail: Rail
    add_page: ttk.Frame
    application: LabelledEntry
    add_button: ttk.Button
    design_button: ttk.Button
    file_button: ttk.Button
    # The page that makes a layout, while it is open
    designer: ttk.Frame | None
    scroll: ScrollableFrame
    empty: ttk.Label
    push_button: ttk.Button
    status: tk.StringVar

    def build(self) -> None:
        self.cards = []
        self.opened = None
        self.designer = None
        self.on_selected = lambda _: None
        self.busy = False
        self.status = tk.StringVar(self)

        body = RailForm(self, self.open_page)
        body.build()
        body.pack(fill="both", expand=True)
        self.rail, self.scroll = body.rail, body.scroll
        self._build_add_page()
        # Off while a call runs, the push button joins them once it is built
        self.buttons = [self.add_button, self.design_button, self.file_button]
        self.bind("<Map>", lambda _: self._offer_found())

        self.read()

    def _offer_found(self) -> None:
        found, self.tokens.found = self.tokens.found, ""

        if found and self._index(found) is None and not self.application.variable.get().strip():
            self.application.variable.set(found)
            self._open(None)

    def build_actions(self, master: tk.Misc) -> ttk.Frame:
        frame = ttk.Frame(master)
        # The status grows upwards, so the button never moves
        _wrapping(ttk.Label(frame, textvariable=self.status)).pack(fill="x")
        self.push_button = ttk.Button(
            frame, text="Push widgets", style="Accent.TButton", command=self.push
        )
        self.push_button.pack(fill="x", pady=(8, 0))
        self.buttons.append(self.push_button)

        return frame

    def _build_add_page(self) -> None:
        page = self.add_page = self._page()
        ttk.Label(page, text="Add widget", style="Panel.Title.TLabel").pack(anchor="w")
        self.empty = _wrapping(ttk.Label(page, text=EMPTY, style="Panel.TLabel"))

        self.application = LabelledEntry(page, "Application ID", limit=20, **PANEL)
        self.application.build()
        self.application.pack(fill="x", pady=(STACK_GAP, 0))

        for key in ("<Return>", "<KP_Enter>"):
            self.application.entry.bind(key, lambda _: self.fetch())

        row = self._row(page)
        self.add_button = ttk.Button(
            row, text="Add widget", style="Panel.Accent.TButton", command=self.fetch
        )
        self.design_button = ttk.Button(
            row, text="Design new...", style="Panel.TButton", command=self.design_new
        )
        self.file_button = ttk.Button(
            row, text="Add from file...", style="Panel.TButton", command=self.add_file
        )
        _flow(row, [self.add_button, self.design_button, self.file_button])
        hint = _wrapping(ttk.Label(page, text=ADD_HINT, style="Panel.Muted.TLabel"))
        hint.pack(fill="x", pady=(STACK_GAP, 0))

    def _page(self) -> ttk.Frame:
        return ttk.Frame(self.scroll.inner, style="Panel.TFrame", padding=PAGE_PADDING)

    @staticmethod
    def _row(page: ttk.Frame) -> ttk.Frame:
        row = ttk.Frame(page, style="Panel.TFrame")
        row.pack(fill="x", pady=(STACK_GAP, 0))
        return row

    def open_page(self, key: str) -> None:
        self._open(next((card for card in self.cards if str(card.frame) == key), None))

    def _open(self, card: Card | None) -> None:
        self.opened = card
        page = card.frame if card else self.add_page

        if self.designer is not None:
            self.designer.destroy()
            self.designer = None
        self.rail.select(str(page) if card else ADD)

        if not page.winfo_manager():
            for other in self.scroll.inner.pack_slaves():
                other.pack_forget()

            page.pack(fill="x")
            self.scroll.canvas.yview_moveto(0)

        self.on_selected(self.cards.index(card) if card else None)

    def read(self) -> None:
        self.from_model(self.state_store.current.widgets)

    def write(self) -> None:
        self.state_store.current.widgets = self.to_model()
        self.state_store.dirty = True
        self.state_store.notify()

    def to_model(self) -> list[Widget]:
        return [card.model() for card in self.cards]

    # The same widget stays open when it is still there, e.g. after saving
    def from_model(self, widgets: list[Widget]) -> None:
        adding = bool(self.cards) and self.opened is None
        known = self.opened.widget.application_id if self.opened else ""

        for card in self.cards:
            card.frame.destroy()

        self.cards = [self._card(widget) for widget in widgets]
        first = self.cards[0] if self.cards and not adding else None
        index = self._index(known)
        self._arrange(first if index is None else self.cards[index])

    def remove_widget(self, index: int) -> None:
        card = self.cards.pop(index)
        card.frame.destroy()
        opened = self.opened

        if opened is card:
            opened = self.cards[min(index, len(self.cards) - 1)] if self.cards else None

        self.write()
        self._arrange(opened)

    def move(self, index: int, offset: int) -> None:
        target = index + offset

        if self.busy or not 0 <= target < len(self.cards):
            return

        card = self.cards.pop(index)
        self.cards.insert(target, card)
        self.write()
        self._arrange(self.opened)

        # The button pressed is disabled at either end, the other one keeps the keyboard there
        for pressed, other in ((card.up, card.down), (card.down, card.up)):
            if _focused(pressed) and pressed.instate(["disabled"]):
                other.focus_set()
                break

    def fetch(self, application_id: str | None = None) -> None:
        if self.busy:
            return

        typed = self.application.variable.get()
        wanted = (typed if application_id is None else application_id).strip()

        if not is_application_id(wanted):
            self.status.set(NO_ID)
            return

        target = self.state_store.current
        self._with_store(
            lambda store: self._run(
                f"Fetching application {wanted}...",
                lambda: _stored(store, wanted),
                lambda token: self._fetch_with(store, wanted, token, target),
            )
        )

    def push(self) -> None:
        if self.busy:
            return

        widgets = self.to_model()

        if not widgets:
            self.status.set("Add a widget first")
            return

        # Checked here first, so nothing reaches the token store or Discord while a value is wrong
        try:
            check_ready((widget, layout(widget.fields)) for widget in widgets)
        except WidgetError as e:
            self._say(str(e))
            self._focus_problem(self.cards)
            return

        self._with_store(lambda store: self._push(store, widgets))

    def _push(self, store: TokenStore, widgets: list[Widget]) -> None:
        def work() -> int:
            push_all(widgets, lambda application_id: _api(store, application_id))
            return len(widgets)

        self._run(
            "Pushing...",
            work,
            lambda count: self.status.set(f"Pushed {count} widget(s) to your profile"),
        )

    # The values that Discord stores, which another program or machine may have pushed
    def pull(self, index: int) -> None:
        if self.busy:
            return

        application_id = self.cards[index].widget.application_id
        target = self.state_store.current
        self._with_store(
            lambda store: self._run(
                f"Loading the values of application {application_id}...",
                lambda: _api(store, application_id).stored(application_id),
                lambda found: self._pulled(application_id, found, target),
            )
        )

    def _pulled(self, application_id: str, found: list[WidgetField], target: Favourite) -> None:
        index = self._index(application_id)

        if self.state_store.current is not target or index is None:
            self.status.set(f"{RELOADED}load the values again")
            return

        current = self.cards[index].model()
        wanted = layout(current.fields)
        count = len({field.name for field in found if fits(field, wanted)})

        if not count:
            self.status.set(f"Discord stores no values for {_title(current)}")
            return

        widget = replace(current, fields=fit([*current.fields, *found], wanted))
        self._place(index, widget)
        self.status.set(f"Filled in {count} value(s) of {_title(widget)}{_changes([], widget)}")

    def _browse(self, url: str) -> None:
        if not webbrowser.open(url):
            self.status.set(f"No browser opened, the address is {url}")

    def replace_token(self, index: int) -> None:
        if self.busy:
            return

        application_id = self.cards[index].widget.application_id
        self._with_store(lambda store: self._replace_token(store, application_id))

    def _replace_token(self, store: TokenStore, application_id: str) -> None:
        token = self._ask_token(application_id)

        if token is None:
            return

        def work() -> str:
            application = WidgetApi(token).application()

            if application.id != application_id:
                msg = f"that bot token belongs to application {application.id}"
                raise WidgetError(msg)

            store.set(token_account(application_id), token)
            return application.name

        def stored(name: str) -> None:
            self.status.set(f"Stored the bot token for {name} ({application_id}) in {store.name}")
            self.tokens.changed()

        self._run(f"Checking the bot token of application {application_id}...", work, stored)

    def forget_token(self, index: int) -> None:
        if self.busy:
            return

        widget = self.cards[index].widget
        title = _title(widget)

        with self.guard():
            sure = messagebox.askyesno(
                "Forget bot token",
                f"Forget the stored bot token of {title}? "
                "Every favourite with this widget uses it.",
                parent=self,
            )

        if sure:
            self._with_store(lambda store: self._forget_token(store, widget, title))

    def _forget_token(self, store: TokenStore, widget: Widget, title: str) -> None:
        def work() -> bool:
            try:
                store.delete(token_account(widget.application_id))
            except TokenNotFoundError:
                return False

            return True

        self._run(
            f"Forgetting the bot token of {title}...",
            work,
            lambda found: self._forgot(title, found=found),
        )

    def _forgot(self, title: str, *, found: bool) -> None:
        if not found:
            self.status.set(f"No bot token is stored for {title}")
            return

        self.status.set(f"Forgot the bot token of {title}")
        self.tokens.changed()

    def design_new(self) -> None:
        application_id = self.application.variable.get().strip()

        if self.busy:
            return

        if not is_application_id(application_id):
            self.status.set(NO_ID)
            return

        index = self._index(application_id)
        self._design(Widget(application_id) if index is None else self.cards[index].widget)

    # Takes the place of the open page; every way out of it goes through _open, which removes it
    def _design(self, widget: Widget) -> None:
        self._open(self.opened)
        page = self.designer = self._page()
        ttk.Label(page, text="Design widget", style="Panel.Title.TLabel").pack(anchor="w")
        ttk.Label(
            page, text=f"Application {widget.application_id}", style="Panel.Muted.TLabel"
        ).pack(anchor="w")

        def use(name: str, surfaces: dict[str, Surface]) -> None:
            self._designed(widget.application_id, name, surfaces)

        form = DesignForm(page, widget.name, widget.surfaces, use, lambda: self._open(self.opened))
        form.build()
        form.pack(fill="x", pady=(STACK_GAP, 0))

        for part in (form.name, *(part for pair in form.stats for part in pair)):
            self._reveal(part.entry, part)

        self._reveal(form.finish, form.finish)

        for other in self.scroll.inner.pack_slaves():
            other.pack_forget()

        page.pack(fill="x")
        self.scroll.canvas.yview_moveto(0)
        form.name.entry.focus_set()

    # The Tab key can reach a part that is out of sight
    def _reveal(self, control: ttk.Widget, part: ttk.Widget) -> None:
        control.bind("<FocusIn>", lambda _: self.scroll.reveal(part), add="+")

    def _designed(self, application_id: str, name: str, surfaces: dict[str, Surface]) -> None:
        index = self._index(application_id)
        current = Widget(application_id) if index is None else self.cards[index].model()
        layout_made = WidgetConfig(surfaces=surfaces)
        widget = layout_made.applied(replace(current, name=name), [])
        self._place(index, widget)
        self.application.variable.set("")
        changes = _changes(current.fields, widget)
        self.status.set(f"Designed {_title(widget)}{changes}. Send layout puts it on Discord")

    # Discord is asked first, so a layout made there is never replaced unseen
    def send_layout(self, index: int) -> None:
        if self.busy:
            return

        widget = self.cards[index].model()

        try:
            to_surfaces(widget.surfaces)
        except WidgetError as e:
            self.status.set(_sentence(str(e)) or "")
            return

        self._with_store(
            lambda store: self._run(
                f"Looking for a layout of {_title(widget)} on Discord...",
                lambda: _api(store, widget.application_id).found(widget.application_id),
                lambda known: self._send_layout(store, widget, known),
            )
        )

    def _send_layout(self, store: TokenStore, widget: Widget, known: WidgetConfig | None) -> None:
        title = _title(widget)

        if known is not None and known.surfaces == widget.surfaces:
            self.status.set(f"Discord already has this layout of {title}")
            return

        if known is not None:
            with self.guard():
                sure = messagebox.askyesno(
                    "Replace layout",
                    f"Discord has another layout for {title}"
                    f"{', and it is published' if not known.draft else ''}. Replace it?",
                    detail="The layout on Discord is lost, the values on the profile stay.",
                    icon="warning",
                    default="no",
                    parent=self,
                )

            if not sure:
                self.status.set("")
                return

        self._run(
            f"Sending the layout of {title}...",
            lambda: _api(store, widget.application_id).send_layout(widget, known),
            lambda sent: self.status.set(
                f"Discord has the layout of {title} now"
                + (f". {DRAFT}. Publish layout shows it to everybody" if sent.draft else "")
            ),
        )

    def publish_layout(self, index: int) -> None:
        if self.busy:
            return

        widget = self.cards[index].widget
        title = _title(widget)

        with self.guard():
            sure = messagebox.askyesno(
                "Publish layout",
                f"Publish the layout that Discord has for {title}?",
                detail="Other people can then see the widget. Send layout comes first when the "
                "layout was changed here.",
                parent=self,
            )

        if not sure:
            return

        self._with_store(
            lambda store: self._run(
                f"Publishing the layout of {title}...",
                lambda: _api(store, widget.application_id).publish(widget.application_id),
                lambda name: self.status.set(f"Published the layout {name}"),
            )
        )

    # Offline: the fields come from the file, Refresh or Push checks them against Discord
    def add_file(self) -> None:
        if self.busy:
            return

        application_id = self.application.variable.get().strip()

        if not is_application_id(application_id):
            self.status.set(NO_ID)
            return

        path = self._pick_file()

        if path is None:
            return

        index = self._index(application_id)
        current = Widget(application_id) if index is None else self.cards[index].model()

        try:
            config, sample = read_file(path)

            if config is not None:
                widget = config.applied(replace(current, name=current.name or config.name), [])
            else:
                # Later entries win in fit, so the sample's values replace the stored ones
                wanted = layout(sample if index is None else current.fields)
                widget = replace(current, fields=fit([*current.fields, *sample], wanted))
        except WidgetError as e:
            self.status.set(str(e))
            return

        self._place(index, widget)
        self.application.variable.set("")
        verb = "Added" if index is None else "Updated"
        changes = _changes(current.fields, widget)
        self.status.set(f"{verb} {_title(widget)} from {path.name}{changes}")

    # None when cancelled, or when the file was meant for a favourite no longer loaded
    def _pick_file(self) -> Path | None:
        target = self.state_store.current

        with self.guard():
            chosen = filedialog.askopenfilename(
                parent=self,
                title="Widget config or sample data",
                filetypes=[("JSON", "*.json"), ("All files", "*")],
            )

        if not chosen:
            return None

        if self.state_store.current is not target:
            self.status.set(f"{RELOADED}add the file again")
            return None

        return Path(chosen)

    def _fetch_with(
        self,
        store: TokenStore,
        application_id: str,
        stored: Token | None,
        target: Favourite,
        problem: str = "",
    ) -> None:
        token = stored or self._ask_token(application_id, problem)

        if token is None:
            self.status.set(problem)
            return

        kept = threading.Event()

        def work() -> tuple[Application, WidgetConfig]:
            api = WidgetApi(token)
            application = api.application()

            if application.id != application_id:
                msg = f"that bot token belongs to application {application.id}"
                raise WidgetError(msg)

            if stored is None:
                store.set(token_account(application_id), token)
                kept.set()

            return application, api.config(application_id)

        # Kept even when Discord then fails to send the config
        def settled() -> None:
            if kept.is_set():
                self.tokens.changed()

        def ask_again() -> None:
            self._fetch_with(
                store,
                application_id,
                None,
                target,
                "Discord does not accept the stored bot token, enter a new one",
            )

        self._run(
            f"Fetching application {application_id}...",
            work,
            lambda result: self._fetched(*result, target),
            None if stored is None else ask_again,
            settled,
        )

    def _fetched(self, application: Application, config: WidgetConfig, target: Favourite) -> None:
        if self.state_store.current is not target:
            self.status.set(f"{RELOADED}add the widget again")
            return

        # The values as they are now, so nothing typed while Discord answered is lost
        index = self._index(application.id)
        known = [] if index is None else self.cards[index].model().fields

        try:
            widget = config.applied(
                Widget(application.id, application.name, known, application.icon), []
            )
        except WidgetError as e:
            self.status.set(str(e))
            return

        self._place(index, widget)

        # Another ID typed meanwhile stays
        if self.application.variable.get().strip() == application.id:
            self.application.variable.set("")

        verb = "Added" if index is None else "Updated"
        message = f"{verb} {widget.name}{_changes(known, widget)}"
        self.status.set(f"{message}. {DRAFT}" if config.draft else message)

    def _index(self, application_id: str) -> int | None:
        ids = [card.widget.application_id for card in self.cards]

        return ids.index(application_id) if application_id in ids else None

    # Swaps in a fresh card for one widget, or appends it, and opens it with the keyboard inside
    def _place(self, index: int | None, widget: Widget) -> None:
        card = self._card(widget)

        if index is None:
            self.cards.append(card)
        else:
            self.cards[index].frame.destroy()
            self.cards[index] = card

        self.write()
        self._arrange(card)
        card.refresh.focus_set()
        self._focus_problem([card])

    def _card(self, widget: Widget) -> Card:
        frame = self._page()
        name = ttk.Label(frame, text=widget.name or "Widget", style="Panel.Title.TLabel")
        _wrapping(name).pack(fill="x")
        ttk.Label(
            frame, text=f"Application {widget.application_id}", style="Panel.Muted.TLabel"
        ).pack(anchor="w")

        def button(row: ttk.Frame, text: str, command: Callable[[], None]) -> ttk.Button:
            return ttk.Button(row, text=text, width=0, style="Panel.TButton", command=command)

        row = self._row(frame)
        up = button(row, "Up", lambda: self.move(self.cards.index(card), -1))
        down = button(row, "Down", lambda: self.move(self.cards.index(card), 1))
        refresh = button(row, "Refresh", lambda: self.fetch(widget.application_id))
        pull = button(row, "Load values", lambda: self.pull(self.cards.index(card)))
        Tooltip(up, "Move this widget up, the order is the order on the profile")
        Tooltip(down, "Move this widget down, the order is the order on the profile")
        Tooltip(refresh, "Fetch the widget's fields from Discord again, keeping values that fit")
        Tooltip(pull, "Fill in the values that Discord stores for this widget")
        _flow(row, [up, down, refresh, pull])
        entries: dict[str, LabelledEntry] = {}

        for field in widget.fields:
            kind = field.kind.name.lower() + (", optional" if field.optional else "")
            entry = LabelledEntry(frame, f"{field.name} ({kind})", limit=None, **PANEL)
            entry.build()
            entry.variable.set(field.value)
            entry.mark(_sentence(problem(field)))
            entry.pack(fill="x", pady=(STACK_GAP, 0))
            self._watch(entry, field)
            entries[field.name] = entry

        if not widget.fields:
            note = _wrapping(ttk.Label(frame, text=NO_DATA, style="Panel.Muted.TLabel"))
            note.pack(fill="x", pady=(STACK_GAP, 0))

        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(STACK_GAP, 0))
        row = self._row(frame)
        app = widget.application_id
        design = button(row, "Design...", lambda: self._design(widget))
        send = button(row, "Send layout", lambda: self.send_layout(self.cards.index(card)))
        publish = button(row, "Publish layout", lambda: self.publish_layout(self.cards.index(card)))
        portal = button(row, "Open portal...", lambda: self._browse(portal_url(app)))
        Tooltip(design, "Choose what the widget shows, values that still fit stay")
        Tooltip(send, "Put this layout on Discord, it asks before it replaces another one")
        Tooltip(publish, "Let other people see the widget with the layout that Discord has")
        Tooltip(portal, "Open the widget editor of this app in the Developer Portal")
        _flow(row, [design, send, publish, portal])
        row = self._row(frame)
        authorize = button(row, "Authorise app...", lambda: self._browse(authorize_url(app)))
        Tooltip(authorize, "Let this app write to your profile, needed once before the first push")
        new_token = button(
            row, "Replace bot token...", lambda: self.replace_token(self.cards.index(card))
        )
        forget = button(row, "Forget bot token", lambda: self.forget_token(self.cards.index(card)))
        remove = button(row, "Remove widget", lambda: self.remove_widget(self.cards.index(card)))
        remove.configure(style="Panel.Danger.TButton")
        _flow(row, [authorize, new_token, forget, remove], last_right=True)
        card = Card(
            widget,
            frame,
            entries,
            refresh=refresh,
            pull=pull,
            up=up,
            down=down,
            design=design,
            send=send,
            publish=publish,
            replace=new_token,
            forget=forget,
            remove=remove,
        )

        return card

    def _watch(self, entry: LabelledEntry, field: WidgetField) -> None:
        def edited(*_: object) -> None:
            entry.mark(_sentence(problem(replace(field, value=entry.variable.get()))))
            self._list()
            self.write()

        entry.variable.trace_add("write", edited)
        self._reveal(entry.entry, entry)

    def _list(self) -> None:
        items = [card.item() for card in self.cards]
        self.rail.set_items([*items, RailItem(ADD, "Add widget", "By application ID", add=True)])

    def _arrange(self, opened: Card | None) -> None:
        if self.cards:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x", pady=(STACK_GAP, 0), before=self.application)

        self._list()
        self._controls()
        self._open(opened)

    def _controls(self) -> None:
        idle = not self.busy
        last = len(self.cards) - 1

        for button in self.buttons:
            _enable(button, enabled=idle)

        for index, card in enumerate(self.cards):
            for control in (
                card.refresh,
                card.pull,
                card.design,
                card.send,
                card.publish,
                card.replace,
                card.forget,
                card.remove,
            ):
                _enable(control, enabled=idle)

            _enable(card.up, enabled=idle and index > 0)
            _enable(card.down, enabled=idle and index < last)

    def _focus_problem(self, cards: list[Card]) -> bool:
        for card in cards:
            for entry in card.entries.values():
                if entry.problem.get():
                    self._open(card)
                    entry.entry.focus_set()
                    self.scroll.reveal(entry)
                    return True

        return False

    # refused runs instead of showing the error when Discord does not accept the bot token,
    # settled runs first whatever the result
    def _run[T](
        self,
        message: str,
        work: Callable[[], T],
        done: Callable[[T], None],
        refused: Callable[[], None] | None = None,
        settled: Callable[[], None] | None = None,
    ) -> None:
        self.busy = True
        self.status.set(message)
        self._controls()

        def finish(result: T | Exception) -> None:
            self.busy = False
            self._controls()

            if settled is not None:
                settled()

            if refused is not None and isinstance(result, Exception) and _refused(result):
                refused()
            elif isinstance(result, Exception):
                self._say(_describe(result))
            else:
                done(result)

        run_in_background(self, work, finish)

    def _say(self, message: str) -> None:
        lines = message.splitlines()

        if len(lines) > STATUS_LINES:
            lines = [*lines[: STATUS_LINES - 1], f"and {len(lines) - STATUS_LINES + 1} more"]

        self.status.set("\n".join(lines))

    # Busy while the store opens, then() gets it unlocked; nothing runs while it stays locked
    def _with_store(self, then: Callable[[TokenStore], None]) -> None:
        self.busy = True
        self._controls()

        def done(store: TokenStore | None) -> None:
            self.busy = False
            self._controls()

            if store is not None:
                then(store)

        self.tokens.store(done)

    def _ask_token(self, application_id: str, problem: str = "") -> Token | None:
        prompt = f"Bot token of application {application_id}"

        while True:
            with self.guard():
                secret = simpledialog.askstring(
                    "Bot token",
                    f"{problem}\n\n{prompt}" if problem else prompt,
                    show="*",
                    parent=self,
                )

            secret = (secret or "").strip()

            if not secret:
                return None

            # A header takes nothing else, and the error it raises would quote the token
            if secret.isascii() and secret.isprintable() and " " not in secret:
                return Token(kind=TokenKind.BOT, access_token=secret)

            problem = UNUSABLE
