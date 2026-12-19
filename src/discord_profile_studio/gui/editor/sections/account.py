import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from tkinter import font, messagebox, ttk

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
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
from discord_profile_studio.core.paths import token_file
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.editor.account_dialogs import (
    WIDGET_PREFIX,
    SignInDialog,
    SignOutDialog,
    describe,
)
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.sections import Section

# Column id, heading and a usual widest value, measured in the list's font to size the column
COLUMNS = (
    ("account", "Account", "Stats (1234567890)"),
    ("kind", "Kind", "widget bot"),
    ("scopes", "Scopes", "identify rpc"),
    ("expires", "Expires", "2026-12-31 (expired)"),
    ("token", "Access token", mask("0" * 12)),
)
# Hidden in this order when the list is too narrow, so the account names never get cut;
# the account column takes whatever width is left
OPTIONAL = ("scopes", "token")
CELL_PAD = 14
FRAME = 10
LOCKED = "The encrypted token store is locked, unlock it to list its tokens"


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
        return "never"

    # The time only matters while the token still works
    moment = token.expires_at.astimezone()

    return f"{moment:%Y-%m-%d} (expired)" if token.expired else f"{moment:%Y-%m-%d %H:%M}"


class AccountSection(EditorSection):
    section: Section = Section.ACCOUNT
    status: tk.StringVar
    backend: tk.StringVar
    backend_info: tk.StringVar
    backend_box: ttk.Combobox
    use_button: ttk.Button
    refresh_button: ttk.Button
    sign_in_button: ttk.Button
    sign_out_button: ttk.Button
    remove_button: ttk.Button
    tree: ttk.Treeview

    def build(self) -> None:
        self._rows: list[Row] = []
        self._generation: int = 0
        self._shown: bool = False
        self._note: str = ""
        self._client_id: str = ""
        self.dialog: tk.Toplevel | None = None
        self.status = tk.StringVar()
        self.backend = tk.StringVar()
        self.backend_info = tk.StringVar()

        # Packed bottom up first, so at the minimum height the list shrinks, not the buttons
        status = ttk.Label(self, textvariable=self.status, justify="left")
        status.pack(side="bottom", fill="x", pady=(6, 0))
        status.bind("<Configure>", lambda event: status.configure(wraplength=event.width))

        actions = ttk.Frame(self)
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        self.refresh_button = ttk.Button(actions, text="Refresh", command=self.refresh)
        self.refresh_button.pack(side="left")
        self.sign_in_button = ttk.Button(actions, text="Sign in...", command=self.sign_in)
        self.sign_in_button.pack(side="left", padx=(8, 0))
        self.remove_button = ttk.Button(
            actions, text="Remove token", style="Danger.TButton", command=self.remove
        )
        self.remove_button.pack(side="right")
        self.sign_out_button = ttk.Button(
            actions, text="Sign out", style="Danger.TButton", command=self.sign_out
        )
        self.sign_out_button.pack(side="right", padx=(0, 8))

        self._build_backend()

        listing = ttk.Frame(self)
        listing.pack(fill="both", expand=True, pady=(10, 0))
        self.tree = ttk.Treeview(
            listing,
            columns=[column for column, *_ in COLUMNS],
            show="headings",
            selectmode="browse",
            height=5,
        )
        scrollbar = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        style = ttk.Style(self)
        body = font.Font(self, font=style.lookup("Treeview", "font") or "TkDefaultFont")
        head = font.Font(self, font=style.lookup("Treeview.Heading", "font") or "TkHeadingFont")
        self.widths: dict[str, int] = {}

        for column, heading, sample in COLUMNS:
            width = max(body.measure(sample), head.measure(heading)) + CELL_PAD
            self.widths[column] = width
            self.tree.heading(column, text=heading, anchor="w")
            self.tree.column(column, width=width, minwidth=width, stretch=False)

        # The border and padding take a few pixels of the reported width
        self.tree.bind("<Configure>", lambda event: self.fit_columns(event.width - FRAME))
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update_buttons())
        self.bind("<Map>", lambda _: self._first_show())
        unwatch = self.tokens.watch(self._tokens_changed)
        self.bind("<Destroy>", lambda _: unwatch(), add="+")
        self._update_buttons()

    def _build_backend(self) -> None:
        box = ttk.Frame(self)
        box.pack(fill="x")
        box.columnconfigure(3, weight=1)
        self.backend_info.set(self._where())

        ttk.Label(box, text="Token backend").grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.backend_box = ttk.Combobox(
            box,
            textvariable=self.backend,
            values=(AUTO, *BACKENDS),
            state="readonly",
            width=16,
        )
        self.backend_box.grid(row=1, column=1, sticky="w")
        self.use_button = ttk.Button(box, text="Use", command=self.use_backend)
        self.use_button.grid(row=1, column=2, sticky="w", padx=(8, 0))
        info = ttk.Label(box, textvariable=self.backend_info, style="Muted.TLabel")
        info.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        info.bind("<Configure>", lambda event: info.configure(wraplength=event.width))

    @staticmethod
    def _where() -> str:
        return f"The encrypted store lives at {token_file()}."

    # Accounts belong to no favourite: nothing to read or write, and no store access
    def read(self) -> None:
        self._render()

    def write(self) -> None:
        pass

    def fit_columns(self, width: int) -> None:
        shown = [column for column, *_ in COLUMNS]

        for column in OPTIONAL:
            if sum(self.widths[name] for name in shown) <= width:
                break

            shown.remove(column)

        if list(self.tree.cget("displaycolumns")) != shown:
            self.tree.configure(displaycolumns=shown)

        # Sized by hand, Tk's own stretching keeps an overflow from before the first layout
        rest = sum(self.widths[name] for name in shown if name != "account")
        self.tree.column("account", width=max(self.widths["account"], width - rest))

    # Opening the store can ask for its passphrase, so it waits until the tab is first shown
    def _first_show(self) -> None:
        if not self._shown:
            self._shown = True
            self.after_idle(self.refresh)

    # Another tab stored or removed a token; before the first show there is nothing to update
    def _tokens_changed(self) -> None:
        if self._shown:
            self.refresh()

    def refresh(self, note: str = "") -> None:
        self._shown = True
        self._note = note or self._note
        self._show_setting()
        self._generation += 1
        generation = self._generation
        self._busy("Reading the token store...")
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

        self._busy("Reading the token store...")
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
        self._render()

        available = ", ".join(name for name, ready in result.available.items() if ready)
        state = " (locked)" if result.locked else ""
        self.backend_info.set(
            f"In use: {result.backend}{state}. Available: {available or 'none'}. {self._where()}"
        )
        self.refresh_button.configure(text="Unlock..." if result.locked else "Refresh")
        self.status.set(self._note or self._summary(result))
        self._note = ""

    def _summary(self, listing: Listing) -> str:
        if listing.locked:
            return LOCKED

        if not listing.rows:
            return f"No accounts are stored in the {listing.backend} backend"

        broken = [row for row in listing.rows if row.token is None]
        summary = f"{len(listing.rows)} token(s) in the {listing.backend} backend"

        if broken:
            summary += f", {len(broken)} could not be read: {broken[0].problem}"

        return summary

    def _failed(self, error: Exception) -> None:
        # A cached key may no longer fit the file, the next use asks for the passphrase again
        if isinstance(error, AuthError):
            self.tokens.forget()

        self._idle()
        self._rows = []
        self._render()
        self.status.set(describe(error))
        self._note = ""

    def _show_setting(self) -> None:
        try:
            name = config.load().token_backend
        except StudioError as e:
            self.status.set(describe(e))
            return

        try:
            self.backend.set(canonical(name))
        except AuthError:
            self.backend.set(name)

    def _render(self) -> None:
        names = self._names()
        selected = self._selected()

        self.tree.delete(*self.tree.get_children())

        for row in self._rows:
            self.tree.insert("", "end", iid=row.account, values=self._values(row, names))

        if selected is not None and self.tree.exists(selected.account):
            self.tree.selection_set(selected.account)

        self._update_buttons()

    @staticmethod
    def label(account: str, names: dict[str, str] | None = None) -> str:
        if not account.startswith(WIDGET_PREFIX):
            return account

        application_id = account.removeprefix(WIDGET_PREFIX)

        return f"{(names or {}).get(application_id) or 'Widget'} ({application_id})"

    def _values(self, row: Row, names: dict[str, str]) -> tuple[str, ...]:
        label = self.label(row.account, names)

        if row.token is None:
            return (label, "", "", "unreadable", "")

        token = row.token
        kind = "widget bot" if row.widget else token.kind.value

        return (
            label,
            kind,
            " ".join(token.scopes or []),
            _expiry(token),
            mask(token.access_token),
        )

    def _selected(self) -> Row | None:
        chosen = self.tree.selection()

        return next((row for row in self._rows if chosen and row.account == chosen[0]), None)

    def _update_buttons(self) -> None:
        row = self._selected()

        self.sign_out_button.state(["!disabled"] if row and not row.widget else ["disabled"])
        self.remove_button.state(["!disabled"] if row and row.widget else ["disabled"])

    def _busy(self, message: str = "") -> None:
        if message:
            self.status.set(message)

        for button in (
            self.refresh_button,
            self.sign_in_button,
            self.sign_out_button,
            self.remove_button,
            self.use_button,
        ):
            button.state(["disabled"])

    def _idle(self) -> None:
        for button in (self.refresh_button, self.sign_in_button, self.use_button):
            button.state(["!disabled"])

        self._update_buttons()

    def use_backend(self) -> None:
        chosen = self.backend.get()

        # Same checks and message as `dps auth store NAME`
        def work() -> str:
            name = canonical(chosen)
            open_store(name)
            # Read after the store opens: a keyring prompt can take long enough for another save
            settings = config.load()
            settings.token_backend = name
            config.save(settings)
            return name

        def finished(result: str | Exception) -> None:
            self._idle()

            if isinstance(result, Exception):
                self.status.set(describe(result))
                return

            self.tokens.forget()
            self.refresh(note=f"The token backend is now {result}")

        self._busy("Opening the token store...")
        run_in_background(self, work, finished)

    def _raise_dialog(self) -> bool:
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift()
            self.dialog.focus_set()
            return True

        return False

    # The buttons wait while the store opens, then then() gets it unlocked
    def _unlocked(self, then: Callable[[TokenStore], None]) -> None:
        def done(store: TokenStore | None) -> None:
            self._idle()

            if store is None:
                self.status.set(LOCKED)
            else:
                then(store)

        self._busy()
        self.tokens.store(done)

    def sign_in(self) -> None:
        if not self._raise_dialog():
            self._unlocked(self._sign_in)

    def _sign_in(self, store: TokenStore) -> None:
        dialog = SignInDialog(self, store, self._done, self._client_id)
        dialog.build()
        dialog.show()
        self.dialog = dialog

    def sign_out(self) -> None:
        row = self._selected()

        if row is not None and not row.widget and not self._raise_dialog():
            self._unlocked(partial(self._sign_out, row))

    def _sign_out(self, row: Row, store: TokenStore) -> None:
        if row.token is not None and row.token.kind is TokenKind.OAUTH:
            dialog = SignOutDialog(self, store, row.account, self._done, self._client_id)
            dialog.build()
            dialog.show()
            self.dialog = dialog
            return

        with self.guard():
            sure = messagebox.askyesno(
                "Sign out",
                f"Remove the token of {row.account!r} from the {store.name} backend?",
                parent=self,
            )

        if sure:
            self._delete(
                store,
                row.account,
                f"Removed the token for {row.account!r} from the {store.name} backend",
            )

    def remove(self) -> None:
        row = self._selected()

        if row is None or not row.widget:
            return

        label = self.label(row.account, self._names())

        with self.guard():
            sure = messagebox.askyesno(
                "Remove token",
                f"Remove the bot token of {label}? "
                "Adding or pushing that widget asks for it again.",
                parent=self,
            )

        if sure:
            self._unlocked(
                lambda store: self._delete(store, row.account, f"Removed the bot token of {label}")
            )

    def _names(self) -> dict[str, str]:
        return {widget.application_id: widget.name for widget in self.state_store.current.widgets}

    def _delete(self, store: TokenStore, account: str, message: str) -> None:
        def finished(result: Exception | None) -> None:
            self._idle()
            self.refresh(note=describe(result) if isinstance(result, Exception) else message)

        self._busy("Removing...")
        run_in_background(self, partial(store.delete, account), finished)

    def _done(self, message: str, client_id: str) -> None:
        self.dialog = None
        self._client_id = client_id or self._client_id
        self.refresh(note=message)
