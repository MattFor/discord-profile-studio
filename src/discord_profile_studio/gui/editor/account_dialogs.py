import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import font as tkfont, ttk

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
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledEntry,
    side_by_side,
)
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.widgets.api import token_account

GAP = 8
DIALOG_PADDING = 20
# Characters a dialog is wide, enough for two fields side by side
DIALOG_WIDTH = 64
# Sent by a form each time its busy flag changes, the form must stay open while it is set
BUSY_EVENT = "<<Busy>>"
WIDGET_PREFIX = token_account("")
HINT = "Approve the request in the browser, Discord then redirects to {uri}"


def describe(error: Exception) -> str:
    if isinstance(error, StudioError):
        return scrub(str(error))

    return unexpected(error)


def _field(
    parent: ttk.Frame, label: str, variable: tk.StringVar, *, secret: bool = False
) -> LabelledEntry:
    field = LabelledEntry(parent, label, limit=None, stacked=True, surface="Panel")
    field.variable = variable
    field.build()

    if secret:
        field.entry.configure(show="*")

    return field


# width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
def _text(parent: ttk.Frame, variable: tk.StringVar, style: str) -> ttk.Label:
    label = ttk.Label(parent, textvariable=variable, style=style, justify="left", width=1)
    label.bind(
        "<Configure>",
        lambda event: label.configure(wraplength=max(event.width - LABEL_EDGES, NOTE_MIN_WRAP)),
    )

    return label


class _Form(ttk.Frame):
    first: ttk.Widget
    message: ttk.Label

    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        done: Callable[[str, str], None],
        cancelled: Callable[[], None],
        client_id: str,
    ) -> None:
        super().__init__(master, style="Panel.TFrame")
        self.store: TokenStore = store
        # Called with the result message and the client ID once the form is gone
        self.done: Callable[[str, str], None] = done
        self.cancelled: Callable[[], None] = cancelled
        self.client_id: tk.StringVar = tk.StringVar(value=client_id)
        self.client_secret: tk.StringVar = tk.StringVar()
        self.status: tk.StringVar = tk.StringVar()
        self.busy: bool = False
        self.buttons: list[ttk.Button] = []

    def cancel(self) -> None:
        # The worker would store or remove a token after the form is gone
        if not self.busy:
            self.destroy()
            self.cancelled()

    def forget(self) -> None:
        self.client_secret.set("")

    # Also reached when a parent goes away, so no way out keeps a secret
    def destroy(self) -> None:
        self.forget()
        super().destroy()

    def _row(self) -> ttk.Frame:
        return ttk.Frame(self, style="Panel.TFrame")

    def _footer(self, text: str, command: Callable[[], None], style: str) -> ttk.Button:
        self.message = _text(self, self.status, "Panel.TLabel")
        self.message.pack(fill="x", pady=(GAP, 0))
        bar = ttk.Frame(self, style="Panel.TFrame")
        bar.pack(fill="x", pady=(GAP, 0))
        action = ttk.Button(bar, text=text, style=style, command=command)
        action.pack(side="left")
        cancel = ttk.Button(bar, text="Cancel", style="Panel.TButton", command=self.cancel)
        cancel.pack(side="left", padx=(GAP, 0))
        self.buttons += [action, cancel]

        return action

    def _say(self, message: str, *, problem: bool = False) -> None:
        self.message.configure(style="Panel.Error.TLabel" if problem else "Panel.TLabel")
        self.status.set(message)

    def _set_busy(self, *, busy: bool) -> None:
        self.busy = busy

        for button in self.buttons:
            button.state(["disabled" if busy else "!disabled"])

        self.event_generate(BUSY_EVENT)

    def _work(self, message: str, work: Callable[[], str]) -> None:
        self._say(message)
        self._set_busy(busy=True)
        run_in_background(self, work, self._finished)

    def _finished(self, result: str | Exception) -> None:
        self._set_busy(busy=False)

        if isinstance(result, Exception):
            self._say(describe(result), problem=True)
            return

        client_id = self.client_id.get().strip()
        self.destroy()
        self.done(result, client_id)


class SignInForm(_Form):
    open_button: ttk.Button
    sign_in_button: ttk.Button

    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        done: Callable[[str, str], None],
        cancelled: Callable[[], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master, store, done, cancelled, client_id)
        self.account: tk.StringVar = tk.StringVar()
        self.redirect_uri: tk.StringVar = tk.StringVar(value=DEFAULT_REDIRECT_URI)
        self.scopes: tk.StringVar = tk.StringVar(value=" ".join(DEFAULT_SCOPES))
        self.link: tk.StringVar = tk.StringVar()
        self.answer: tk.StringVar = tk.StringVar()
        self.hint: tk.StringVar = tk.StringVar()
        self.expected_state: str = ""

    def build(self) -> None:
        names = self._row()
        account = _field(names, "Account", self.account)
        side_by_side(names, account, _field(names, "Client ID", self.client_id))
        names.pack(fill="x")
        access = self._row()
        side_by_side(
            access,
            _field(access, "Client secret", self.client_secret, secret=True),
            _field(access, "Scopes", self.scopes),
        )
        access.pack(fill="x", pady=(STACK_GAP, 0))
        _field(self, "Redirect URI", self.redirect_uri).pack(fill="x", pady=(STACK_GAP, 0))

        self.open_button = ttk.Button(
            self, text="Open in browser", style="Panel.TButton", command=self.open_browser
        )
        self.open_button.pack(anchor="w", pady=(STACK_GAP, 0))

        link = _field(self, "Sign-in page", self.link)
        link.entry.state(["readonly"])
        copy = ttk.Button(link, text="Copy", style="Panel.TButton", command=self.copy_link)
        copy.grid(row=1, column=1, sticky="ns", padx=(GAP, 0))
        link.pack(fill="x", pady=(STACK_GAP, 0))
        _text(self, self.hint, "Panel.Muted.TLabel").pack(fill="x", pady=(GAP, 0))
        _field(self, "Redirect URL or code", self.answer, secret=True).pack(
            fill="x", pady=(STACK_GAP, 0)
        )

        self.buttons += [self.open_button, copy]
        self.sign_in_button = self._footer("Sign in", self.submit, "Panel.Accent.TButton")

        # A changed client, redirect or scope makes the opened page useless
        for variable in (self.client_id, self.redirect_uri, self.scopes):
            variable.trace_add("write", lambda *_: self._stale())

        self._stale()
        self.first = account.entry

    def forget(self) -> None:
        super().forget()
        self.answer.set("")
        self._stale()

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
            self._say(describe(e), problem=True)
            return

        self.link.set(url)
        self.expected_state = state
        opened = webbrowser.open(url)

        if opened:
            self._say("Paste the redirect URL or the code above")
        else:
            self._say("Could not open a browser, copy the sign-in page into one", problem=True)

    def copy_link(self) -> None:
        if self.link.get():
            self.clipboard_clear()
            self.clipboard_append(self.link.get())

    def submit(self) -> None:
        account = self.account.get().strip()
        flow = self._flow()

        if not account:
            self._say("Enter a name for the account", problem=True)
            return

        if account.startswith(WIDGET_PREFIX):
            self._say(
                f"Names starting with {WIDGET_PREFIX} are kept for widget bot tokens", problem=True
            )
            return

        if not flow.client_secret:
            self._say("Enter the client secret of the application", problem=True)
            return

        if not self.expected_state:
            self._say("Open the sign-in page first", problem=True)
            return

        try:
            code = extract_code(self.answer.get(), self.expected_state)
        except StudioError as e:
            self._say(describe(e), problem=True)
            return

        store = self.store

        def work() -> str:
            store.set(account, flow.exchange(code))
            return f"Stored a token for {account!r} in the {store.name} backend"

        self._work("Signing in...", work)


class SignOutForm(_Form):
    check: ttk.Checkbutton
    credentials: ttk.Frame
    sign_out_button: ttk.Button

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        master: tk.Misc,
        store: TokenStore,
        account: str,
        done: Callable[[str, str], None],
        cancelled: Callable[[], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master, store, done, cancelled, client_id)
        self.account: str = account
        self.revoke: tk.BooleanVar = tk.BooleanVar(value=False)
        self.question: tk.StringVar = tk.StringVar(
            value=f"Remove the token of {account!r} from the {store.name} backend."
        )

    def build(self) -> None:
        _text(self, self.question, "Panel.TLabel").pack(fill="x")
        self.check = ttk.Checkbutton(
            self,
            text="Also revoke it at Discord",
            style="Panel.TCheckbutton",
            variable=self.revoke,
            command=self._toggle,
        )
        self.check.pack(anchor="w", pady=(GAP, 0))
        self.credentials = self._row()
        side_by_side(
            self.credentials,
            _field(self.credentials, "Client ID", self.client_id),
            _field(self.credentials, "Client secret", self.client_secret, secret=True),
        )

        self.sign_out_button = self._footer("Sign out", self.submit, "Panel.Danger.TButton")
        self.first = self.sign_out_button

    def _toggle(self) -> None:
        if self.revoke.get():
            self.credentials.pack(fill="x", pady=(GAP, 0), after=self.check)
        else:
            self.credentials.pack_forget()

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
            self._say("Revoking needs the client ID and secret of the application", problem=True)
            return

        def work() -> str:
            # Revoked first, so a failed revoke keeps the token, as `dps auth logout` does
            token = store.get(account)

            if flow is not None:
                flow.revoke(token)

            store.delete(account)
            return f"Removed the token for {account!r} from the {store.name} backend"

        self._work("Signing out...", work)


class _Dialog[F: (SignInForm, SignOutForm)](tk.Toplevel):
    form: F

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.body: ttk.Frame = ttk.Frame(self, style="Panel.TFrame", padding=DIALOG_PADDING)

    def _open(self, title: str) -> None:
        self.title(title)
        self.resizable(width=True, height=False)
        width = tkfont.nametofont("TkDefaultFont", root=self).measure("0") * DIALOG_WIDTH
        self.minsize(width + 2 * DIALOG_PADDING, 1)
        self.body.columnconfigure(0, weight=1, minsize=width)
        self.body.pack(fill="both", expand=True)
        self.form.build()
        self.form.grid(sticky="ew")
        self.form.first.focus_set()

    def show(self) -> None:
        self.transient(self.master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _: self.cancel())

    def cancel(self) -> None:
        self.form.cancel()

    def _closing(self, done: Callable[[str, str], None]) -> Callable[[str, str], None]:
        def finished(message: str, client_id: str) -> None:
            self.destroy()
            done(message, client_id)

        return finished


class SignInDialog(_Dialog[SignInForm]):
    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        done: Callable[[str, str], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master)
        self.form = SignInForm(self.body, store, self._closing(done), self.destroy, client_id)

    def build(self) -> None:
        self._open("Sign in with Discord")


class SignOutDialog(_Dialog[SignOutForm]):
    def __init__(
        self,
        master: tk.Misc,
        store: TokenStore,
        account: str,
        done: Callable[[str, str], None],
        client_id: str = "",
    ) -> None:
        super().__init__(master)
        self.form = SignOutForm(
            self.body, store, account, self._closing(done), self.destroy, client_id
        )

    def build(self) -> None:
        self._open("Sign out")
