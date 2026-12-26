import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from tkinter import messagebox, ttk

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.find import Found
from discord_profile_studio.auth.redaction import mask
from discord_profile_studio.auth.store import (
    AUTO,
    BACKENDS,
    TokenStore,
    availability,
    canonical,
    open_store,
)
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AuthError, StudioError, TokenNotFoundError
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.paths import token_file
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.rail import Rail, RailItem
from discord_profile_studio.gui.components.rail_form import RailForm
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.editor.account_dialogs import (
    BUSY_EVENT,
    MESSAGE_EVENT,
    WIDGET_PREFIX,
    Form,
    SignInForm,
    SignOutForm,
    describe,
)
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledCombo,
)
from discord_profile_studio.gui.editor.find_form import FindForm
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.widgets.api import token_account

PAGE_PADDING = (20, 18)
GAP = 8
# The rail's key of the sign-in page, no account name can hold a null character
SIGN_IN = "\0"
FIND = "\0find"
FACTS = (tr("Kind"), tr("Application"), tr("Scopes"), tr("Expires"), tr("Access token"))
LOCKED = tr("The encrypted token store is locked, unlock it to list its tokens")


@dataclass(slots=True, frozen=True)
class Row:
    account: str
    token: Token | None
    problem: str = ""

    @property
    def widget(self) -> bool:
        return self.account.startswith(WIDGET_PREFIX)


@dataclass(slots=True, frozen=True)
class Listing:
    backend: str
    available: dict[str, bool]
    rows: list[Row]
    locked: bool


def _rows(store: TokenStore) -> list[Row]:
    rows: list[Row] = []

    for account in store.accounts():
        try:
            rows.append(Row(account, store.get(account)))
        except TokenNotFoundError:
            continue  # A keyring index entry whose token was removed outside the app
        except StudioError as e:
            rows.append(Row(account, None, describe(e)))

    return sorted(rows, key=lambda row: (row.widget, row.account.casefold()))


def _expiry(token: Token) -> str:
    if token.expires_at is None:
        return tr("never")

    # The time only matters while the token still works
    moment = token.expires_at.astimezone()

    if token.expired:
        return tr("{date} (expired)", date=f"{moment:%Y-%m-%d}")

    return f"{moment:%Y-%m-%d %H:%M}"


def _facts(row: Row) -> dict[str, str]:
    application = row.account.removeprefix(WIDGET_PREFIX) if row.widget else ""
    token = row.token

    if token is None:
        return {tr("Application"): application, tr("Expires"): tr("unreadable")}

    return {
        tr("Kind"): tr("widget bot") if row.widget else token.kind.value,
        tr("Application"): application,
        tr("Scopes"): " ".join(token.scopes or []),
        tr("Expires"): _expiry(token),
        tr("Access token"): mask(token.access_token),
    }


def _advice(row: Row) -> str:
    if row.token is None:
        fix = tr("Remove it.") if row.widget else tr("Sign out to remove it, then sign in again.")
        return f"{row.problem}\n{fix}"

    if row.token.expired:
        return tr(
            "Discord no longer accepts this token. "
            "Sign in again with the same account name to replace it."
        )

    return ""


def _item(row: Row, names: dict[str, str]) -> RailItem:
    token = row.token
    expired = token is not None and token.expired
    title, summary = row.account, tr("Never expires")

    if row.widget:
        summary = row.account.removeprefix(WIDGET_PREFIX)
        title = names.get(summary) or tr("Widget")
    elif token is not None and token.expires_at is not None:
        summary = tr("Until {date}", date=f"{token.expires_at.astimezone():%Y-%m-%d}")

    if token is None or expired:
        summary = tr("Expired") if expired else tr("Unreadable")

    group = tr("Widget bots") if row.widget else tr("Accounts")

    return RailItem(row.account, title, summary, problem=token is None or expired, group=group)


# width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
def _text(parent: ttk.Frame, variable: tk.StringVar, style: str) -> ttk.Label:
    label = ttk.Label(parent, textvariable=variable, style=style, justify="left", width=1)
    label.bind(
        "<Configure>",
        lambda event: label.configure(wraplength=max(event.width - LABEL_EDGES, NOTE_MIN_WRAP)),
    )

    return label


class AccountSection(EditorSection):
    section: Section = Section.ACCOUNT
    status: tk.StringVar
    message: ttk.Label
    backend: tk.StringVar
    backend_info: tk.StringVar
    # In the aside, they exist only once it is built
    backend_box: ttk.Combobox
    use_button: ttk.Button
    refresh_button: ttk.Button
    rail: Rail
    scroll: ScrollableFrame
    page: ttk.Frame
    title: tk.StringVar
    home: ttk.Frame
    details: ttk.Frame
    retry_button: ttk.Button
    sign_in_button: ttk.Button
    sign_out_button: ttk.Button
    remove_button: ttk.Button

    def build(self) -> None:
        self._rows: list[Row] = []
        self._generation: int = 0
        self._shown: bool = False
        self._note: str = ""
        self._note_problem: bool = False
        self._client_id: str = ""
        # The rail's key of the open page, None while the home page shows
        self.opened: str | None = None
        self.form: Form | None = None
        # The page that was open before the page that signs in or finds
        self._before: str | None = None
        # The open form belongs to a store that is no longer the chosen one
        self._outdated: bool = False
        # Had the focus when the last message appeared, so only the window comes back to it
        self._kept_focus: tk.Misc | None = None
        self.busy: bool = False
        self.status = tk.StringVar()
        self.backend = tk.StringVar()
        self.backend_info = tk.StringVar(value=self._where())
        self.refresh_text: tk.StringVar = tk.StringVar(value=tr("Refresh"))

        # Packed first, so at the minimum height the page shrinks, not the message
        self.message = _text(self, self.status, "TLabel")
        self.message.pack(side="bottom", fill="x", pady=(6, 0))
        body = RailForm(self, self.open_page)
        body.build()
        body.pack(fill="both", expand=True)
        self.rail, self.scroll = body.rail, body.scroll

        self.page = ttk.Frame(self.scroll.inner, style="Panel.TFrame", padding=PAGE_PADDING)
        self.page.pack(fill="x")
        self.title = tk.StringVar(value=tr("Accounts"))
        _text(self.page, self.title, "Panel.Title.TLabel").pack(fill="x")
        self._build_home()
        self._build_details()
        self._bind_keys(self.page)
        # What a running store or sign-in blocks, the aside adds its own
        self.controls: list[ttk.Button] = [self.retry_button, self.sign_in_button]

        self.bind("<Map>", lambda _: self._first_show())
        self.winfo_toplevel().bind("<FocusIn>", lambda _: self._look(), add="+")
        unwatch = self.tokens.watch(self._tokens_changed)
        self.bind("<Destroy>", lambda _: unwatch(), add="+")
        self._render()

    # Shown while no token can be: before the first load, or with an empty, locked or broken store
    def _build_home(self) -> None:
        self.home = ttk.Frame(self.page, style="Panel.TFrame")
        self.home_title: tk.StringVar = tk.StringVar(value=tr("Accounts"))
        self.home_note: tk.StringVar = tk.StringVar()
        _text(self.home, self.home_note, "Panel.Muted.TLabel").pack(fill="x")
        self.retry_button = ttk.Button(
            self.home, style="Panel.Accent.TButton", command=self.refresh
        )
        self.sign_in_button = ttk.Button(
            self.home, text=tr("Sign in..."), style="Panel.Accent.TButton", command=self.sign_in
        )

    def _build_details(self) -> None:
        self.details = ttk.Frame(self.page, style="Panel.TFrame")
        self.details.columnconfigure(1, weight=1)
        self.facts: dict[str, tk.StringVar] = {}
        self.fact_labels: dict[str, tuple[ttk.Label, ttk.Label]] = {}

        for index, name in enumerate(FACTS):
            self.facts[name] = tk.StringVar()
            caption = ttk.Label(self.details, text=name, style="Panel.Muted.TLabel")
            caption.grid(row=index, column=0, sticky="nw", padx=(0, 24), pady=(0, 14))
            value = _text(self.details, self.facts[name], "Panel.TLabel")
            value.grid(row=index, column=1, sticky="ew", pady=(0, 14))
            self.fact_labels[name] = caption, value

        self.advice: tk.StringVar = tk.StringVar()
        self.advice_label: ttk.Label = _text(self.details, self.advice, "Panel.Muted.TLabel")
        self.advice_label.grid(row=len(FACTS), column=0, columnspan=2, sticky="ew", pady=(0, 14))
        self.sign_out_button = ttk.Button(
            self.details, text=tr("Sign out"), style="Panel.Danger.TButton", command=self.sign_out
        )
        self.remove_button = ttk.Button(
            self.details, text=tr("Remove token"), style="Panel.Danger.TButton", command=self.remove
        )

        for button in (self.sign_out_button, self.remove_button):
            button.grid(row=len(FACTS) + 1, column=0, columnspan=2, sticky="e", pady=(4, 0))

    def build_aside(self, master: tk.Misc) -> ttk.Frame:
        aside = ttk.Frame(master, padding=PAGE_PADDING)
        ttk.Label(aside, text=tr("Token store"), style="Heading.TLabel").pack(anchor="w")
        field = LabelledCombo(aside, tr("Backend"), (AUTO, *BACKENDS), stacked=True)
        field.variable = self.backend
        field.build()
        field.pack(fill="x", pady=(STACK_GAP, 0))
        self.backend_box = field.combo
        self.use_button = ttk.Button(field, text=tr("Use"), command=self.use_backend)
        self.use_button.grid(row=1, column=1, sticky="ns", padx=(GAP, 0))
        _text(aside, self.backend_info, "Muted.TLabel").pack(fill="x", pady=(STACK_GAP, 0))
        self.refresh_button = ttk.Button(
            aside, textvariable=self.refresh_text, command=self.refresh
        )
        self.refresh_button.pack(anchor="w", pady=(STACK_GAP, 0))
        self.controls += [self.use_button, self.refresh_button]
        self._update_buttons()

        return aside

    @staticmethod
    def _where() -> str:
        return tr("The encrypted store lives at {path}.", path=token_file())

    # Accounts belong to no favourite: nothing to read or write, and no store access
    def read(self) -> None:
        self._render()

    def write(self) -> None:
        pass

    def open_page(self, key: str) -> None:
        if key == SIGN_IN:
            self.sign_in()
        elif key == FIND:
            self.find()
        elif key != self.opened and self._leave():
            self.opened = key
            self.scroll.turn()

        # Also puts the rail back on the page that stays when nothing was opened
        self._render()

    # Opening the store can ask for its passphrase, so it waits until the tab is first shown
    def _first_show(self) -> None:
        if not self._shown:
            self._shown = True
            self.after_idle(self.refresh)

    # Another tab stored or removed a token; before the first show there is nothing to update
    def _tokens_changed(self) -> None:
        if self._shown:
            self.refresh()

    def refresh(self, note: str = "", *, problem: bool = False) -> None:
        self._shown = True

        if note:
            self._note, self._note_problem = note, problem

        self._show_setting()
        self._generation += 1
        generation = self._generation
        self._busy(tr("Reading the token store..."))
        self.tokens.opened(lambda result: self._opened(result, generation))

    def _opened(self, opened: TokenStore | Exception, generation: int) -> None:
        # A newer refresh started while the store opened
        if generation != self._generation:
            return

        if isinstance(opened, Exception):
            self._failed(opened)
            return

        if isinstance(opened, EncryptedFileStore) and opened.locked and not opened.initialized:
            # Nothing stored yet, so no passphrase to ask for until a token is added
            self._load(opened.name, None)
            return

        # Kept by TokenAccess for the window; None only when the passphrase prompt was cancelled
        self.tokens.store(lambda store: self._load(opened.name, store, locked=store is None))

    def _load(self, backend: str, store: TokenStore | None, *, locked: bool = False) -> None:
        self._generation += 1
        generation = self._generation

        def work() -> Listing:
            rows = [] if store is None else _rows(store)
            return Listing(backend, availability(), rows, locked)

        self._busy(tr("Reading the token store..."))
        run_in_background(self, work, lambda result: self._loaded(result, generation))

    def _loaded(self, result: Listing | Exception, generation: int) -> None:
        # A newer refresh started while this one ran
        if generation != self._generation:
            return

        self._idle()

        if isinstance(result, Exception):
            self._failed(result)
            return

        self._rows = result.rows

        if result.locked:
            self._set_home(
                tr("Token store is locked"),
                tr("The tokens show up here once the store is unlocked."),
                tr("Unlock..."),
            )
        else:
            self._set_home(
                tr("No tokens yet"),
                tr(
                    "Sign in to add the first account, or let Find credentials take the tokens of "
                    "own applications."
                ),
            )

        self._render()

        available = ", ".join(name for name, ready in result.available.items() if ready)
        used = (
            tr("In use: {backend} (locked).", backend=result.backend)
            if result.locked
            else tr("In use: {backend}.", backend=result.backend)
        )
        found = tr("Available: {backends}.", backends=available or tr("none"))
        self.backend_info.set(f"{used} {found} {self._where()}")
        self.refresh_text.set(tr("Unlock...") if result.locked else tr("Refresh"))

        if self._note:
            self._say(self._note, problem=self._note_problem)
        else:
            broken = any(row.token is None for row in result.rows)
            self._say(self._summary(result), problem=broken)

        self._note = ""

    def _summary(self, listing: Listing) -> str:
        if listing.locked:
            return LOCKED

        if not listing.rows:
            return tr("No accounts are stored in the {backend} backend", backend=listing.backend)

        broken = [row for row in listing.rows if row.token is None]

        if broken:
            return tr(
                "Tokens in the {backend} backend: {count}. Not readable: {broken}, {problem}",
                backend=listing.backend,
                count=len(listing.rows),
                broken=len(broken),
                problem=broken[0].problem,
            )

        return tr(
            "Tokens in the {backend} backend: {count}",
            backend=listing.backend,
            count=len(listing.rows),
        )

    def _failed(self, error: Exception) -> None:
        # A cached key may no longer fit the file, the next use asks for the passphrase again
        if isinstance(error, AuthError):
            self.tokens.forget()

        self._idle()
        self._rows = []
        self._set_home(
            tr("Token store cannot be read"),
            tr("The reason is shown at the bottom. Try again or choose another backend."),
            tr("Try again"),
        )
        # Nothing is known about the store any more
        self.backend_info.set(self._where())
        self.refresh_text.set(tr("Refresh"))
        self._render()
        kept = f"{self._note}\n" if self._note and self._note_problem else ""
        self._say(kept + describe(error), problem=True)
        self._note = ""

    def _show_setting(self) -> None:
        try:
            name = config.load().token_backend
        except StudioError as e:
            # Kept for later, the store is read next and says so in the same place
            self._note, self._note_problem = describe(e), True
            return

        try:
            self.backend.set(canonical(name))
        except AuthError:
            self.backend.set(name)

    def _set_home(self, title: str, note: str, retry: str = "") -> None:
        self.home_title.set(title)
        self.home_note.set(note)
        self.retry_button.configure(text=retry)
        shown, hidden = self.retry_button, self.sign_in_button

        if not retry:
            shown, hidden = hidden, shown

        hidden.pack_forget()
        shown.pack(anchor="w", pady=(STACK_GAP, 0))

    def _render(self) -> None:
        accounts = [row.account for row in self._rows]

        # The token of an open sign-out page was removed elsewhere
        if self.opened not in {SIGN_IN, FIND, *accounts}:
            self._leave()

        if self.form is None and self.opened not in accounts:
            self.opened = accounts[0] if accounts else None

        self._render_rail()
        row = self._selected()

        if self.form is not None:
            titles = {SIGN_IN: tr("Sign in with Discord"), FIND: tr("Find credentials")}
            self.title.set(titles.get(self.opened or "", tr("Sign out")))
            self._show(self.form)
        elif row is not None:
            self._show_token(row)
        else:
            self.title.set(self.home_title.get())
            self._show(self.home)

        self._update_buttons()

    def _render_rail(self) -> None:
        names = self._names()
        accounts = [_item(row, names) for row in self._rows if not row.widget]
        bots = [_item(row, names) for row in self._rows if row.widget]
        sign_in = RailItem(
            SIGN_IN, tr("Sign in"), tr("Add an account"), add=True, group=tr("Accounts")
        )
        find = RailItem(FIND, tr("Find"), tr("Bot tokens"), icon=icons.SEARCH, group=tr("Accounts"))
        items = [*accounts, sign_in, find, *bots]
        opened = next((item.key for item in items if item.key == self.opened), None)

        # Only a row that goes away loses its mark
        if opened is None and self.rail.selected is not None:
            self.rail.set_items([])

        self.rail.set_items(items)

        if opened is not None and self.rail.selected != opened:
            self.rail.select(opened)

    def _show_token(self, row: Row) -> None:
        self.title.set(_item(row, self._names()).title)
        facts = _facts(row)

        for name, labels in self.fact_labels.items():
            value = facts.get(name, "")
            self.facts[name].set(value)

            for label in labels:
                label.grid() if value else label.grid_remove()

        broken = row.token is None or row.token.expired
        self.fact_labels["Expires"][1].configure(
            style="Panel.Error.TLabel" if broken else "Panel.TLabel"
        )
        self.advice.set(_advice(row))
        shown, hidden = self.sign_out_button, self.remove_button

        if row.widget:
            shown, hidden = hidden, shown

        hidden.grid_remove()
        shown.grid()
        self.advice_label.grid() if broken else self.advice_label.grid_remove()
        self._show(self.details)

    def _show(self, content: ttk.Frame) -> None:
        if content.winfo_manager():
            return

        for other in (self.home, self.details):
            other.pack_forget()

        content.pack(fill="x", pady=(STACK_GAP, 0))

    @staticmethod
    def label(account: str, names: dict[str, str] | None = None) -> str:
        if not account.startswith(WIDGET_PREFIX):
            return account

        application_id = account.removeprefix(WIDGET_PREFIX)

        return f"{(names or {}).get(application_id) or tr('Widget')} ({application_id})"

    def _selected(self) -> Row | None:
        return next((row for row in self._rows if row.account == self.opened), None)

    # A form that signs in or out blocks the same buttons and keeps its page open
    def _update_buttons(self) -> None:
        signing = self.form is not None and self.form.busy
        blocked = self.busy or signing
        row = None if blocked else self._selected()

        for button in self.controls:
            button.state(["disabled" if blocked else "!disabled"])

        self.sign_out_button.state(["!disabled"] if row and not row.widget else ["disabled"])
        self.remove_button.state(["!disabled"] if row and row.widget else ["disabled"])

        if self.rail.locked != signing:
            self.rail.lock(locked=signing)

    def _say(self, message: str, *, problem: bool = False) -> None:
        self.message.configure(style="Error.TLabel" if problem else "TLabel")
        self.status.set(message)

    def _busy(self, message: str = "") -> None:
        if message:
            self._say(message)

        self.busy = True
        self._update_buttons()

    def _idle(self) -> None:
        self.busy = False
        self._update_buttons()

    def use_backend(self) -> None:
        if not self.may_leave():
            return

        chosen = self.backend.get()

        # Same checks and message as `dps auth store NAME`
        def work() -> str:
            name = canonical(chosen)
            open_store(name)
            return name

        # On the Tk thread like every other save of the settings, so none overwrites another
        def store(name: str) -> str | StudioError:
            try:
                settings = config.load()
                settings.token_backend = name
                config.save(settings)
            except StudioError as e:
                return e

            return name

        def finished(result: str | Exception) -> None:
            self._idle()

            if isinstance(result, str):
                result = store(result)

            if isinstance(result, Exception):
                self._say(describe(result), problem=True)
                return

            # An open form would still write to the old store, a busy one closes once its job ends
            self._outdated = not self._leave(asked=True)
            self._render()
            self.tokens.forget()
            self.refresh(note=tr("The token backend is now {result}", result=result))

        self._busy(tr("Opening the token store..."))
        run_in_background(self, work, finished)

    # A secret is long and shown once, so one that was typed does not go without a question
    def may_leave(self) -> bool:
        if not isinstance(self.form, SignInForm) or not self.form.client_secret.get():
            return True

        with self.guard():
            return messagebox.askyesno(
                tr("Sign-in not finished"),
                tr("Leave the sign-in?"),
                detail=tr("The client secret in the form is lost."),
                icon="warning",
                default="no",
                parent=self,
            )

    # False while the form is signing in or out, a worker would outlive its page
    def _leave(self, *, asked: bool = False) -> bool:
        if self.form is not None:
            if self.form.busy or not (asked or self.may_leave()):
                return False

            self.form.destroy()
            self.form = None

        return True

    # The buttons wait while the store opens, then then() gets it unlocked
    def _unlocked(self, then: Callable[[TokenStore], None]) -> None:
        def done(store: TokenStore | None) -> None:
            self._idle()

            if store is None:
                self._say(LOCKED)
            else:
                then(store)

        self._busy()
        self.tokens.store(done)

    def sign_in(self) -> None:
        if not self.busy and not isinstance(self.form, SignInForm):
            self._unlocked(self._sign_in)

    def _sign_in(self, store: TokenStore, client_id: str = "", secret: str = "") -> None:
        if self._leave():
            form = SignInForm(
                self.page, store, self._done, self._cancelled, client_id or self._client_id
            )
            form.client_secret.set(secret)
            self._open_form(form, SIGN_IN)

    def find(self) -> None:
        if not self.busy and not isinstance(self.form, FindForm) and self._leave():
            form = FindForm(self.page, self.tokens, self._done, self._cancelled, self._client_id)
            form.sign_in = self._sign_in_with
            self._open_form(form, FIND)

    def _sign_in_with(self, found: Found) -> None:
        self._unlocked(partial(self._sign_in, client_id=found.application_id, secret=found.value))

    def _look(self) -> None:
        if isinstance(self.form, FindForm):
            self.form.look()

    def sign_out(self) -> None:
        row = self._selected()

        if row is not None and not row.widget and self.form is None:
            self._unlocked(partial(self._sign_out, row))

    def _sign_out(self, row: Row, store: TokenStore) -> None:
        if row.token is not None and row.token.kind is TokenKind.OAUTH:
            if self._leave():
                form = SignOutForm(
                    self.page, store, row.account, self._done, self._cancelled, self._client_id
                )
                self._open_form(form, row.account)

            return

        with self.guard():
            sure = messagebox.askyesno(
                tr("Sign out"),
                tr(
                    "Remove the token of '{account}' from the {name} backend?",
                    account=row.account,
                    name=store.name,
                ),
                parent=self,
            )

        if sure:
            self._delete(
                store,
                row.account,
                tr(
                    "Removed the token for '{account}' from the {name} backend",
                    account=row.account,
                    name=store.name,
                ),
            )

    def remove(self) -> None:
        row = self._selected()

        if row is None or not row.widget:
            return

        label = self.label(row.account, self._names())

        with self.guard():
            sure = messagebox.askyesno(
                tr("Remove token"),
                tr(
                    "Remove the bot token of {label}? "
                    "Adding or pushing that widget asks for it again.",
                    label=label,
                ),
                parent=self,
            )

        if sure:
            self._unlocked(
                lambda store: self._delete(
                    store, row.account, tr("Removed the bot token of {label}", label=label)
                )
            )

    def _names(self) -> dict[str, str]:
        return {widget.application_id: widget.name for widget in self.state_store.current.widgets}

    def _delete(self, store: TokenStore, account: str, message: str) -> None:
        def finished(result: Exception | None) -> None:
            self._idle()
            failed = isinstance(result, Exception)
            self.refresh(note=describe(result) if failed else message, problem=failed)

        self._busy(tr("Removing..."))
        run_in_background(self, partial(store.delete, account), finished)

    def _open_form(self, form: Form, key: str) -> None:
        if key in {SIGN_IN, FIND}:
            self._before = self.opened

        self.form = form
        self._outdated = False
        self.opened = key
        form.build()
        form.bind(BUSY_EVENT, lambda _: self._update_buttons())
        form.bind(MESSAGE_EVENT, lambda _: self._form_said(form))
        self._bind_keys(form)
        self._render()
        self.scroll.turn()

        # Opening the store can take long enough to leave the tab
        if self.winfo_viewable():
            form.first.focus_set()

    def _bind_keys(self, widget: tk.Misc) -> None:
        for child in widget.winfo_children():
            child.bind("<FocusIn>", lambda _, child=child: self._focus_in(child), add="+")
            child.bind("<FocusOut>", lambda _, child=child: self._focus_out(child), add="+")
            child.bind("<Escape>", lambda _: self.form and self.form.cancel())
            self._bind_keys(child)

    # Back from the browser the same field gets the focus again, the message must stay in view
    def _focus_in(self, widget: tk.Misc) -> None:
        if widget is not self._kept_focus:
            self._kept_focus = None
            self.scroll.reveal(widget)

    def _focus_out(self, widget: tk.Misc) -> None:
        if self.focus_lastfor() is not widget:
            self._kept_focus = None

    def _form_said(self, form: Form) -> None:
        if not self._outdated:
            self._kept_focus = self.focus_lastfor()
            self.scroll.reveal(form.message)
            return

        # The next message of an outdated form is the failure of its job
        message = form.status.get()
        form.cancel()

        # A store that is still being read shows the note once it is done
        if self.busy:
            self._note, self._note_problem = message, True
        else:
            self._say(message, problem=True)

    def _cancelled(self) -> None:
        if self.opened in {SIGN_IN, FIND}:
            self.opened = self._before

        self.form = None
        self._render()
        self._catch_focus()

    # Tk hands the focus of a destroyed widget to the window
    def _catch_focus(self) -> None:
        if self.focus_lastfor() is self.winfo_toplevel():
            self.rail.canvas.focus_set()

    def _done(self, message: str, client_id: str) -> None:
        # The new account opens once it is listed
        if isinstance(self.form, SignInForm):
            self.opened = self.form.account.get().strip()
        elif isinstance(self.form, FindForm):
            self.opened = token_account(client_id)
            self.tokens.found = client_id

        self.form = None
        self._client_id = client_id or self._client_id
        self._catch_focus()
        self.refresh(note=message)
