import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.auth.oauth import (
    DEFAULT_REDIRECT_URI,
    DEFAULT_SCOPES,
    OAuthFlow,
    extract_code,
    new_state,
)
from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.widgets.api import token_account

PAD = 12
WRAP = 440
ENTRY_WIDTH = 48
WIDGET_PREFIX = token_account("")
HINT = "Approve the request in the browser, Discord then redirects to {uri}"


def describe(error: Exception) -> str:
    if isinstance(error, StudioError):
        return scrub(str(error))

    return unexpected(error)


def _row(
    parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, show: str = ""
) -> ttk.Entry:
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
    entry = ttk.Entry(parent, textvariable=variable, show=show, width=ENTRY_WIDTH)
    entry.grid(row=row, column=1, columnspan=2, sticky="ew", pady=2)

    return entry


class _Dialog(tk.Toplevel):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.status: tk.StringVar = tk.StringVar()
        self.busy: bool = False
        self.buttons: list[ttk.Button] = []

    def show(self) -> None:
        self.transient(self.master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _: self.cancel())

    def cancel(self) -> None:
        # The worker would store or remove a token after the dialog is gone
        if not self.busy:
            self.destroy()

    def _footer(
        self, body: ttk.Frame, row: int, text: str, command: Callable[[], None], style: str
    ) -> ttk.Button:
        ttk.Label(body, textvariable=self.status, wraplength=WRAP, justify="left").grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )
        bar = ttk.Frame(body)
        bar.grid(row=row + 1, column=0, columnspan=3, sticky="e", pady=(PAD, 0))
        cancel = ttk.Button(bar, text="Cancel", command=self.cancel)
        cancel.pack(side="right")
        action = ttk.Button(bar, text=text, style=style, command=command)
        action.pack(side="right", padx=(0, 8))
        self.buttons += [action, cancel]

        return action

    def _work[T](
        self, message: str, work: Callable[[], T], done: Callable[[T | Exception], None]
    ) -> None:
        self.busy = True
        self.status.set(message)

        for button in self.buttons:
            button.state(["disabled"])

        def finish(result: T | Exception) -> None:
            self.busy = False

            for button in self.buttons:
                button.state(["!disabled"])

            done(result)

        run_in_background(self, work, finish)


class SignInDialog(_Dialog):
    open_button: ttk.Button
    sign_in_button: ttk.Button

    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        done: Callable[[str, str], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master)
        self.store: TokenStore = store
        # Called with the result message and the client ID once a token is stored
        self.done: Callable[[str, str], None] = done
        self.account: tk.StringVar = tk.StringVar()
        self.client_id: tk.StringVar = tk.StringVar(value=client_id)
        self.client_secret: tk.StringVar = tk.StringVar()
        self.redirect_uri: tk.StringVar = tk.StringVar(value=DEFAULT_REDIRECT_URI)
        self.scopes: tk.StringVar = tk.StringVar(value=" ".join(DEFAULT_SCOPES))
        self.link: tk.StringVar = tk.StringVar()
        self.answer: tk.StringVar = tk.StringVar()
        self.hint: tk.StringVar = tk.StringVar()
        self.expected_state: str = ""

    def build(self) -> None:
        self.title("Sign in with Discord")
        self.resizable(width=True, height=False)

        body = ttk.Frame(self, padding=PAD)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        first = _row(body, 0, "Account", self.account)
        _row(body, 1, "Client ID", self.client_id)
        _row(body, 2, "Client secret", self.client_secret, show="*")
        _row(body, 3, "Redirect URI", self.redirect_uri)
        _row(body, 4, "Scopes", self.scopes)

        self.open_button = ttk.Button(body, text="Open in browser", command=self.open_browser)
        self.open_button.grid(row=5, column=1, sticky="w", pady=(8, 4))

        ttk.Label(body, text="Sign-in page").grid(row=6, column=0, sticky="w", pady=2)
        ttk.Entry(body, textvariable=self.link, state="readonly").grid(
            row=6, column=1, sticky="ew", pady=2
        )
        copy = ttk.Button(body, text="Copy", command=self.copy_link)
        copy.grid(row=6, column=2, sticky="e", padx=(8, 0), pady=2)
        ttk.Label(body, textvariable=self.hint, style="Muted.TLabel", wraplength=WRAP).grid(
            row=7, column=1, columnspan=2, sticky="w", pady=(0, 4)
        )
        _row(body, 8, "Redirect URL or code", self.answer, show="*")

        self.buttons += [self.open_button, copy]
        self.sign_in_button = self._footer(body, 9, "Sign in", self.submit, "TButton")

        # A changed client, redirect or scope makes the opened page useless
        for variable in (self.client_id, self.redirect_uri, self.scopes):
            variable.trace_add("write", lambda *_: self._stale())

        self._stale()
        first.focus_set()

    def _flow(self) -> OAuthFlow:
        return OAuthFlow(
            self.client_id.get().strip(),
            self.client_secret.get().strip(),
            self.redirect_uri.get().strip(),
        )

    def _stale(self) -> None:
        self.expected_state = ""
        self.link.set("")
        self.hint.set(HINT.format(uri=self.redirect_uri.get().strip()))

    def open_browser(self) -> None:
        state = new_state()

        try:
            url = self._flow().authorize_url(tuple(self.scopes.get().split()), state=state)
        except StudioError as e:
            self.status.set(describe(e))
            return

        self.link.set(url)
        self.expected_state = state
        opened = webbrowser.open(url)
        self.status.set(
            "Paste the redirect URL or the code below"
            if opened
            else "Could not open a browser, copy the sign-in page into one"
        )

    def copy_link(self) -> None:
        if self.link.get():
            self.clipboard_clear()
            self.clipboard_append(self.link.get())

    def submit(self) -> None:
        account = self.account.get().strip()
        flow = self._flow()

        if not account:
            self.status.set("Enter a name for the account")
            return

        if account.startswith(WIDGET_PREFIX):
            self.status.set(f"Names starting with {WIDGET_PREFIX} are kept for widget bot tokens")
            return

        if not flow.client_secret:
            self.status.set("Enter the client secret of the application")
            return

        if not self.expected_state:
            self.status.set("Open the sign-in page first")
            return

        try:
            code = extract_code(self.answer.get(), self.expected_state)
        except StudioError as e:
            self.status.set(describe(e))
            return

        store = self.store

        def work() -> str:
            store.set(account, flow.exchange(code))
            return f"Stored a token for {account!r} in the {store.name} backend"

        self._work("Signing in...", work, self._finished)

    def _finished(self, result: str | Exception) -> None:
        if isinstance(result, Exception):
            self.status.set(describe(result))
            return

        client_id = self.client_id.get().strip()
        self.destroy()
        self.done(result, client_id)


class SignOutDialog(_Dialog):
    sign_out_button: ttk.Button

    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        account: str,
        done: Callable[[str, str], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master)
        self.store: TokenStore = store
        self.account: str = account
        # Called with the result message and the client ID once the token is gone
        self.done: Callable[[str, str], None] = done
        self.revoke: tk.BooleanVar = tk.BooleanVar(value=False)
        self.client_id: tk.StringVar = tk.StringVar(value=client_id)
        self.client_secret: tk.StringVar = tk.StringVar()
        self.entries: list[ttk.Entry] = []

    def build(self) -> None:
        self.title("Sign out")
        self.resizable(width=True, height=False)

        body = ttk.Frame(self, padding=PAD)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        ttk.Label(
            body,
            text=f"Remove the token of {self.account!r} from the {self.store.name} backend.",
            wraplength=WRAP,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Checkbutton(
            body,
            text="Also revoke it at Discord",
            variable=self.revoke,
            command=self._toggle,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 4))
        self.entries = [
            _row(body, 2, "Client ID", self.client_id),
            _row(body, 3, "Client secret", self.client_secret, show="*"),
        ]

        self.sign_out_button = self._footer(body, 4, "Sign out", self.submit, "Danger.TButton")
        self._toggle()
        self.sign_out_button.focus_set()

    def _toggle(self) -> None:
        for entry in self.entries:
            entry.state(["!disabled"] if self.revoke.get() else ["disabled"])

    def submit(self) -> None:
        store = self.store
        account = self.account
        flow = (
            OAuthFlow(
                self.client_id.get().strip(),
                self.client_secret.get().strip(),
                DEFAULT_REDIRECT_URI,
            )
            if self.revoke.get()
            else None
        )

        if flow is not None and not (flow.client_id and flow.client_secret):
            self.status.set("Revoking needs the client ID and secret of the application")
            return

        def work() -> str:
            # Revoked first, so a failed revoke keeps the token, as `dps auth logout` does
            token = store.get(account)

            if flow is not None:
                flow.revoke(token)

            store.delete(account)
            return f"Removed the token for {account!r} from the {store.name} backend"

        self._work("Signing out...", work, self._finished)

    def _finished(self, result: str | Exception) -> None:
        if isinstance(result, Exception):
            self.status.set(describe(result))
            return

        client_id = self.client_id.get().strip()
        self.destroy()
        self.done(result, client_id)
