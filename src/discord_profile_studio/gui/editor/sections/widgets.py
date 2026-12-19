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
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.editor.fields import LabelledEntry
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
STATUS_MIN_WRAP = 160
TITLE_CHARS = 28
EMPTY = (
    "This favourite has no widgets. Enter the Application ID of a Developer Portal app "
    "that has a widget, then choose Add widget."
)
NO_DATA = "The widget shows no user data, there is nothing to fill in"
REFUSED = "Discord rejected the request: 401"
UNUSABLE = "That is not a bot token, it has a space or an invisible or non-English character"
DRAFT = "Its widget config is a draft, only the app's developers can see it"

type Control = ttk.Button | ttk.Menubutton


@dataclass(slots=True)
class Card:
    # Application, name and field layout; the values live in the entries
    widget: Widget
    frame: ttk.Labelframe
    entries: dict[str, LabelledEntry]
    refresh: ttk.Button
    up: ttk.Button
    down: ttk.Button
    token: ttk.Menubutton
    remove: ttk.Button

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
                "store a new one with Bot token > Replace"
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


def _enable(control: Control, *, enabled: bool) -> None:
    control.state(["!disabled" if enabled else "disabled"])


# The window's keyboard focus, held while the app is in the background too
def _focused(widget: tk.Misc) -> bool:
    return str(widget.tk.call("focus", "-lastfor", widget)) == str(widget)


class WidgetsSection(EditorSection):
    section: Section = Section.WIDGETS
    cards: list[Card]
    busy: bool
    application: LabelledEntry
    add_button: ttk.Button
    sample_button: ttk.Button
    scroll: ScrollableFrame
    empty: ttk.Label
    push_button: ttk.Button
    status: tk.StringVar

    def build(self) -> None:
        self.cards = []
        self.busy = False

        bar = ttk.Frame(self)
        bar.pack(fill="x")

        # Label on top, so the ID keeps its width beside both buttons in the narrowest window
        self.application = LabelledEntry(bar, "Application ID", limit=20, stacked=True)
        self.application.build()

        for key in ("<Return>", "<KP_Enter>"):
            self.application.entry.bind(key, lambda _: self.fetch())

        self.add_button = ttk.Button(bar, text="Add widget", command=self.fetch)
        self.sample_button = ttk.Button(bar, text="Add from sample...", command=self.add_sample)
        # Buttons packed first so a narrow pane shortens the entry, never cuts a button off
        self.sample_button.pack(side="right", anchor="s", padx=(4, 0))
        self.add_button.pack(side="right", anchor="s", padx=(8, 0))
        self.application.pack(side="left", fill="x", expand=True)

        # Created before the footer so Tab reaches the widgets first
        self.scroll = ScrollableFrame(self)
        self.scroll.build()
        # width=1 on wrapping labels: one that asks for its wrapped width feeds back into the layout
        self.empty = ttk.Label(
            self.scroll.inner, text=EMPTY, style="Muted.TLabel", justify="left", width=1
        )
        self.scroll.canvas.bind(
            "<Configure>",
            lambda event: self.empty.configure(wraplength=max(event.width - 8, STATUS_MIN_WRAP)),
            add="+",
        )

        footer = ttk.Frame(self)
        # Packed before the list so a long status can never be squeezed out at the minimum size
        footer.pack(side="bottom", fill="x")
        self.scroll.pack(fill="both", expand=True, pady=8)

        self.push_button = ttk.Button(footer, text="Push widgets", command=self.push)
        self.push_button.pack(side="left", anchor="n")

        self.status = tk.StringVar()
        status = ttk.Label(footer, textvariable=self.status, justify="left", width=1)
        status.pack(side="left", fill="x", expand=True, padx=(8, 0))
        footer.bind(
            "<Configure>",
            lambda event: status.configure(
                wraplength=max(event.width - self.push_button.winfo_width() - 8, STATUS_MIN_WRAP)
            ),
        )

        self.read()

    def read(self) -> None:
        self.from_model(self.state_store.current.widgets)

    def write(self) -> None:
        self.state_store.current.widgets = self.to_model()
        self.state_store.dirty = True
        self.state_store.notify()

    def to_model(self) -> list[Widget]:
        return [card.model() for card in self.cards]

    def from_model(self, widgets: list[Widget]) -> None:
        for card in self.cards:
            card.frame.destroy()

        self.cards = [self._card(widget) for widget in widgets]
        self._arrange()

    def remove_widget(self, index: int) -> None:
        self.cards.pop(index).frame.destroy()
        self._arrange()
        self.write()

    def move(self, index: int, offset: int) -> None:
        target = index + offset

        if self.busy or not 0 <= target < len(self.cards):
            return

        card = self.cards.pop(index)
        self.cards.insert(target, card)
        self._arrange()
        self.write()

        # The button pressed is disabled at either end, the other one keeps the keyboard there
        for pressed, other in ((card.up, card.down), (card.down, card.up)):
            if _focused(pressed) and pressed.instate(["disabled"]):
                other.focus_set()
                break

        self.scroll.reveal(card.frame)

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
                    "store one with Bot token > Replace"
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
        self.write()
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
        self.write()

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

    # Swaps in a fresh card for one widget, or appends it, and keeps the keyboard in that card
    def _place(self, index: int | None, widget: Widget) -> None:
        card = self._card(widget)

        if index is None:
            self.cards.append(card)
        else:
            self.cards[index].frame.destroy()
            self.cards[index] = card

        self._arrange()

        if index is not None:
            card.refresh.focus_set()

        if not self._focus_problem([card]):
            self.scroll.reveal(card.frame)

    def _card(self, widget: Widget) -> Card:
        frame = ttk.Labelframe(self.scroll.inner, text=_title(widget), padding=8)
        entries: dict[str, LabelledEntry] = {}

        for field in widget.fields:
            entry = LabelledEntry(frame, f"{field.name} ({field.kind.name.lower()})", limit=None)
            entry.build()
            entry.variable.set(field.value)
            entry.mark(_sentence(problem(field.kind, field.value)))
            entry.pack(fill="x", pady=2)
            self._watch(entry, field)
            entries[field.name] = entry

        if not widget.fields:
            ttk.Label(frame, text=NO_DATA, style="Muted.TLabel").pack(anchor="w")

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 0))

        # Natural widths, so the row fits the card in the narrowest window
        refresh = ttk.Button(
            row, text="Refresh", width=0, command=lambda: self.fetch(widget.application_id)
        )
        up = ttk.Button(
            row, text="Up", width=0, command=lambda: self.move(self.cards.index(card), -1)
        )
        down = ttk.Button(
            row, text="Down", width=0, command=lambda: self.move(self.cards.index(card), 1)
        )
        Tooltip(refresh, "Fetch the widget's fields from Discord again, keeping values that fit")
        Tooltip(up, "Move this widget up, the order is the order on the profile")
        Tooltip(down, "Move this widget down, the order is the order on the profile")
        token = ttk.Menubutton(row, text="Bot token", width=0)
        menu = tk.Menu(token, tearoff=False)
        menu.add_command(
            label="Replace...", command=lambda: self.replace_token(self.cards.index(card))
        )
        menu.add_command(label="Forget", command=lambda: self.forget_token(self.cards.index(card)))
        token.configure(menu=menu)
        remove = ttk.Button(
            row,
            text="Remove",
            width=0,
            style="Danger.TButton",
            command=lambda: self.remove_widget(self.cards.index(card)),
        )

        for control in (refresh, up, down, token):
            control.pack(side="left", padx=(0, 4))

        remove.pack(side="right")
        card = Card(widget, frame, entries, refresh, up, down, token, remove)

        return card

    def _watch(self, entry: LabelledEntry, field: WidgetField) -> None:
        def edited(*_: object) -> None:
            entry.mark(_sentence(problem(field.kind, entry.variable.get())))
            self.write()

        entry.variable.trace_add("write", edited)
        entry.entry.bind("<FocusIn>", lambda _: self.scroll.reveal(entry), add="+")

    # Repacked in place, never unpacked, so the card keeps the keyboard focus it had
    def _arrange(self) -> None:
        packed = self.scroll.inner.pack_slaves()

        for index, card in enumerate(self.cards):
            if index:
                card.frame.pack(fill="x", pady=(0, 8), after=self.cards[index - 1].frame)
            elif packed and packed[0] is not card.frame:
                card.frame.pack(fill="x", pady=(0, 8), before=packed[0])
            else:
                card.frame.pack(fill="x", pady=(0, 8))

            # Tab follows the stacking order, not the packing order
            card.frame.tk.call("raise", str(card.frame))

        if self.cards:
            self.empty.pack_forget()
        else:
            self.empty.pack(anchor="w", fill="x")

        self._controls()

    def _controls(self) -> None:
        idle = not self.busy
        last = len(self.cards) - 1

        for button in (self.add_button, self.sample_button, self.push_button):
            _enable(button, enabled=idle)

        for index, card in enumerate(self.cards):
            for control in (card.refresh, card.token, card.remove):
                _enable(control, enabled=idle)

            _enable(card.up, enabled=idle and index > 0)
            _enable(card.down, enabled=idle and index < last)

    def _focus_problem(self, cards: list[Card]) -> bool:
        for card in cards:
            for entry in card.entries.values():
                if entry.problem.get():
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
