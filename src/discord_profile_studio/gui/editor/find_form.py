import os
import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.auth.find import (
    COPIED_ID,
    COPIED_SECRET,
    Found,
    credentials,
    search,
)
from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import files
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.editor.account_dialogs import GAP, Form, describe, wrapped
from discord_profile_studio.gui.editor.fields import STACK_GAP
from discord_profile_studio.gui.tokens import TokenAccess
from discord_profile_studio.widgets.api import PORTAL_URL, Application, WidgetApi, token_account

INTRO = tr(
    "Takes the bot tokens and client secrets of own applications. Copy one in the Developer "
    "Portal and come back to this window, or choose the folder of a bot. Nothing is stored "
    "before Store is chosen."
)
NOTHING = tr("Nothing found yet")
CLIPBOARD = tr("the clipboard")


class FindForm(Form):
    results: ttk.Frame
    store_button: ttk.Button
    # Set before build: what a found client secret is for
    sign_in: Callable[[Found], None]

    def __init__(
        self,
        master: tk.Misc,
        tokens: TokenAccess,
        done: Callable[[str, str], None],
        cancelled: Callable[[], None],
        client_id: str,
    ) -> None:
        super().__init__(master, done, cancelled, client_id)
        self.tokens: TokenAccess = tokens
        self.found: dict[str, Found] = {}
        # Of the bot tokens, by their value
        self.chosen: dict[str, tk.BooleanVar] = {}
        self.kept: list[Application] = []

    def build(self) -> None:
        wrapped(self, INTRO, "Panel.TLabel").pack(fill="x")
        row = self._row()
        row.pack(fill="x", pady=(STACK_GAP, 0))
        portal = ttk.Button(
            row,
            text=tr("Open portal"),
            style="Panel.TButton",
            command=lambda: webbrowser.open(PORTAL_URL),
        )
        folder = ttk.Button(
            row, text=tr("Choose folder..."), style="Panel.TButton", command=self.choose_folder
        )
        portal.pack(side="left")
        folder.pack(side="left", padx=(GAP, 0))
        self.results = self._row()
        self.results.pack(fill="x", pady=(GAP, 0))

        self.buttons += [portal, folder]
        self.store_button = self._footer(tr("Store"), self.submit, "Panel.Accent.TButton")
        self.first = folder

        self._say(NOTHING)
        environment = "\n".join(f"{name}={value}" for name, value in os.environ.items())
        self._add(credentials(environment, tr("the environment")))
        self.look()

    def forget(self) -> None:
        super().forget()
        self.found.clear()
        self.chosen.clear()

    # What was copied, each time the window gets the focus back
    def look(self) -> None:
        if self.busy:
            return

        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return

        if COPIED_ID.fullmatch(text):
            if text != self.client_id.get():
                self.client_id.set(text)
                self._say(
                    tr(
                        "Application {application}. Now copy its bot token or its client secret",
                        application=text,
                    )
                )

            return

        application_id = self.client_id.get().strip()

        # The portal copies a bare secret, so it counts only after the ID of its application
        if application_id and COPIED_SECRET.fullmatch(text):
            self._add([Found(CLIPBOARD, application_id, bot=False, value=text)])
        else:
            self._add(credentials(text, CLIPBOARD))

    def choose_folder(self) -> None:
        with self.tokens.guard():
            chosen = files.folder(self, tr("Folder of the bot"))

        if not chosen:
            return

        def finished(result: list[Found] | Exception) -> None:
            self._set_busy(busy=False)

            if isinstance(result, Exception):
                self._say(describe(result), problem=True)
            elif not result:
                self._say(tr("No bot token or client secret in {chosen}", chosen=chosen))
            else:
                self._add(result)
                self._say(tr("Found {count}", count=len(self.found)))

        self._say(tr("Looking in {chosen}...", chosen=chosen))
        self._set_busy(busy=True)
        run_in_background(self, lambda: search(chosen), finished)

    def _add(self, found: list[Found]) -> None:
        new = [one for one in found if one.value not in self.found]

        for one in new:
            self.found[one.value] = one
            self._show(one)

        # Without news the message stays, it can say what Discord refused
        if new:
            self._say(tr("Found {count}", count=len(self.found)))

        self._update_store()

    def _show(self, found: Found) -> None:
        row = ttk.Frame(self.results, style="Panel.TFrame")
        row.pack(fill="x", pady=(GAP, 0))
        about = {"application": found.application_id}

        if found.bot:
            chosen = self.chosen[found.value] = tk.BooleanVar(self, value=True)
            ttk.Checkbutton(
                row,
                text=tr("Bot token of application {application}", **about)
                if found.application_id
                else tr("Bot token"),
                variable=chosen,
                style="Panel.TCheckbutton",
                command=self._update_store,
            ).pack(anchor="w")
        else:
            secret = tr("Client secret of application {application}", **about)
            ttk.Label(row, text=secret, style="Panel.TLabel").pack(anchor="w")

        wrapped(row, tr("From {source}", source=found.source), "Panel.Muted.TLabel").pack(fill="x")

        if not found.bot:
            button = ttk.Button(
                row,
                text=tr("Sign in..."),
                style="Panel.TButton",
                command=lambda: self.sign_in(found),
            )
            button.pack(anchor="w", pady=(GAP, 0))
            self.buttons.append(button)

    def _update_store(self) -> None:
        ready = not self.busy and any(chosen.get() for chosen in self.chosen.values())
        self.store_button.state(["!disabled" if ready else "disabled"])

    def _set_busy(self, *, busy: bool) -> None:
        super()._set_busy(busy=busy)
        self._update_store()

    # Only now: opening the store can ask for its passphrase, or for a new one
    def submit(self) -> None:
        self._set_busy(busy=True)
        self.tokens.store(self._store)

    def _store(self, store: TokenStore | None) -> None:
        self._set_busy(busy=False)

        if store is None:
            self._say(tr("Nothing was stored, the token store did not open"), problem=True)
            return

        tokens = [self.found[value] for value, chosen in self.chosen.items() if chosen.get()]

        # One that Discord refuses must not keep the others out
        def work() -> str:
            refused: list[str] = []

            for found in tokens:
                token = Token(kind=TokenKind.BOT, access_token=found.value)

                try:
                    application = WidgetApi(token).application()
                    store.set(token_account(application.id), token)
                except StudioError as e:
                    refused.append(f"{found.source}: {describe(e)}")
                else:
                    self.kept.append(application)

            if not self.kept:
                raise StudioError("\n".join(refused))

            names = ", ".join(f"{one.name} ({one.id})" for one in self.kept)

            return "\n".join([tr("Stored the bot token of {names}", names=names), *refused])

        self._work(tr("Checking with Discord..."), work)

    def _finished(self, result: str | Exception) -> None:
        if self.kept:
            self.client_id.set(self.kept[-1].id)

        super()._finished(result)
