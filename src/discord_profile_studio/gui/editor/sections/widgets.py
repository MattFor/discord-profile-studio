import json
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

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
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.models.widget import Widget, WidgetField
from discord_profile_studio.widgets.api import (
    UNSENDABLE,
    WidgetApi,
    WidgetConfig,
    check_ready,
    push_all,
    token_account,
)
from discord_profile_studio.widgets.spec import (
    fit,
    from_payload,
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
    "Use the ID of a Developer Portal app that has a widget. Its fields come from Discord, "
    "or from a sample JSON file when you are offline."
)
NO_DATA = "The widget shows no user data, there is nothing to fill in"
REFUSED = "Discord rejected the request: 401"
UNUSABLE = "That is not a bot token, it has a space or an invisible or non-English character"
DRAFT = "Its widget config is a draft, only the app's developers can see it"


@dataclass(slots=True)
class Card:
    # Application, name and field layout; the values live in the entries
    widget: Widget
    frame: ttk.Frame
    entries: dict[str, LabelledEntry]
    refresh: ttk.Button
    up: ttk.Button
    down: ttk.Button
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
        return Widget(
            self.widget.application_id,
            self.widget.name,
            [
                WidgetField(field.name, field.kind, self.entries[field.name].variable.get())
                for field in self.widget.fields
            ],
        )


# Studio errors are worded for users and scrubbed where they quote Discord, others may hold anything
def _describe(error: Exception) -> str:
    if isinstance(error, StudioError):
        return str(error)

    return unexpected(error)


def _refused(error: Exception) -> bool:
    return isinstance(error, WidgetError) and str(error).startswith((REFUSED, UNSENDABLE))


# The config is the first thing a push asks for, so a revoked token is always caught here
class _StoredApi(WidgetApi):
    def config(self, application_id: str) -> WidgetConfig:
        try:
            return super().config(application_id)
        except WidgetError as e:
            if not _refused(e):
                raise

            msg = (
                f"Discord does not accept the bot token of application {application_id}, "
                "store a new one with Replace bot token"
            )
            raise WidgetError(msg) from e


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
    sample_button: ttk.Button
    scroll: ScrollableFrame
    empty: ttk.Label
    push_button: ttk.Button
    status: tk.StringVar

    def build(self) -> None:
        self.cards = []
        self.opened = None
        self.on_selected = lambda _: None
        self.busy = False
        self.status = tk.StringVar(self)

        body = RailForm(self, self.open_page)
        body.build()
        body.pack(fill="both", expand=True)
        self.rail, self.scroll = body.rail, body.scroll
        self._build_add_page()
        # Off while a call runs, the push button joins them once it is built
        self.buttons = [self.add_button, self.sample_button]

        self.read()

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
        self.sample_button = ttk.Button(
            row, text="Add from sample...", style="Panel.TButton", command=self.add_sample
        )
        _flow(row, [self.add_button, self.sample_button])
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
            self.status.set("Enter the numeric ID of the widget's application")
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
        def api_for(application_id: str) -> WidgetApi:
            token = _stored(store, application_id)

            if token is None:
                msg = (
                    f"no bot token for application {application_id}, "
                    "store one with Replace bot token"
                )
                raise WidgetError(msg)

            return _StoredApi(token)

        def work() -> int:
            push_all(widgets, api_for)
            return len(widgets)

        self._run(
            "Pushing...",
            work,
            lambda count: self.status.set(f"Pushed {count} widget(s) to your profile"),
        )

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

    # Offline: the fields come from the sample, Refresh or Push checks them against Discord
    def add_sample(self) -> None:
        if self.busy:
            return

        application_id = self.application.variable.get().strip()

        if not is_application_id(application_id):
            self.status.set("Enter the numeric ID of the widget's application")
            return

        path = self._pick_sample()

        if path is None:
            return

        try:
            sample = from_payload(json.loads(path.read_text(encoding="utf-8-sig")))
        except json.JSONDecodeError as e:
            self.status.set(f"{path.name}: not valid JSON: {e}")
            return
        except (OSError, UnicodeDecodeError) as e:
            self.status.set(f"could not read {path.name}: {e}")
            return
        except WidgetError as e:
            self.status.set(f"{path.name}: {e}")
            return

        index = self._index(application_id)

        if index is None:
            widget = Widget(application_id, "", fit(sample, layout(sample)))
        else:
            # Later entries win in fit, so the sample's values replace the stored ones
            current = self.cards[index].model()
            fields = fit([*current.fields, *sample], layout(current.fields))
            widget = Widget(application_id, current.name, fields)

        self._place(index, widget)
        self.application.variable.set("")
        missing = len(problems(widget.fields, layout(widget.fields)))
        verb = "Added" if index is None else "Updated"
        self.status.set(
            f"{verb} {_title(widget)} from {path.name}"
            + (f", {missing} value(s) to fill in" if missing else "")
        )

    # None when cancelled, or when the sample was meant for a favourite no longer loaded
    def _pick_sample(self) -> Path | None:
        target = self.state_store.current

        with self.guard():
            chosen = filedialog.askopenfilename(
                parent=self,
                title="Sample data of the widget",
                filetypes=[("JSON", "*.json"), ("All files", "*")],
            )

        if not chosen:
            return None

        if self.state_store.current is not target:
            self.status.set("Another favourite was loaded meanwhile, add the sample again")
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

        def work() -> tuple[str, WidgetConfig]:
            api = WidgetApi(token)
            application = api.application()

            if application.id != application_id:
                msg = f"that bot token belongs to application {application.id}"
                raise WidgetError(msg)

            if stored is None:
                store.set(token_account(application_id), token)
                kept.set()

            return application.name, api.config(application_id)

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
            lambda result: self._fetched(application_id, *result, target),
            None if stored is None else ask_again,
            settled,
        )

    def _fetched(
        self,
        application_id: str,
        name: str,
        config: WidgetConfig,
        target: Favourite,
    ) -> None:
        if self.state_store.current is not target:
            self.status.set("Another favourite was loaded while fetching, add the widget again")
            return

        # The values as they are now, so nothing typed while Discord answered is lost
        index = self._index(application_id)
        known = [] if index is None else self.cards[index].model().fields
        widget = Widget(application_id, name, fit(known, config.fields))
        dropped = [
            field
            for field in known
            if field.value.strip() and config.fields.get(field.name) is not field.kind
        ]

        self._place(index, widget)

        # Another ID typed meanwhile stays
        if self.application.variable.get().strip() == application_id:
            self.application.variable.set("")

        missing = len(problems(widget.fields, config.fields))
        message = f"{'Added' if index is None else 'Updated'} {widget.name}"

        if missing:
            message += f", {missing} value(s) to fill in"

        if dropped:
            message += f", dropped {len(dropped)} value(s) the widget no longer shows"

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
        Tooltip(up, "Move this widget up, the order is the order on the profile")
        Tooltip(down, "Move this widget down, the order is the order on the profile")
        Tooltip(refresh, "Fetch the widget's fields from Discord again, keeping values that fit")
        _flow(row, [up, down, refresh])
        entries: dict[str, LabelledEntry] = {}

        for field in widget.fields:
            caption = f"{field.name} ({field.kind.name.lower()})"
            entry = LabelledEntry(frame, caption, limit=None, **PANEL)
            entry.build()
            entry.variable.set(field.value)
            entry.mark(_sentence(problem(field.kind, field.value)))
            entry.pack(fill="x", pady=(STACK_GAP, 0))
            self._watch(entry, field)
            entries[field.name] = entry

        if not widget.fields:
            note = _wrapping(ttk.Label(frame, text=NO_DATA, style="Panel.Muted.TLabel"))
            note.pack(fill="x", pady=(STACK_GAP, 0))

        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(STACK_GAP, 0))
        row = self._row(frame)
        replace = button(
            row, "Replace bot token...", lambda: self.replace_token(self.cards.index(card))
        )
        forget = button(row, "Forget bot token", lambda: self.forget_token(self.cards.index(card)))
        remove = button(row, "Remove widget", lambda: self.remove_widget(self.cards.index(card)))
        remove.configure(style="Panel.Danger.TButton")
        _flow(row, [replace, forget, remove], last_right=True)
        card = Card(widget, frame, entries, refresh, up, down, replace, forget, remove)

        return card

    def _watch(self, entry: LabelledEntry, field: WidgetField) -> None:
        def edited(*_: object) -> None:
            entry.mark(_sentence(problem(field.kind, entry.variable.get())))
            self._list()
            self.write()

        entry.variable.trace_add("write", edited)
        entry.entry.bind("<FocusIn>", lambda _: self.scroll.reveal(entry), add="+")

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
            for control in (card.refresh, card.replace, card.forget, card.remove):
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
