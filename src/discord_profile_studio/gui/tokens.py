import tkinter as tk
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from tkinter import messagebox, simpledialog

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.auth.store import TokenStore, open_store
from discord_profile_studio.core.exceptions import AuthError

TITLE = "Token store"
ASK = "Passphrase of the encrypted token store"
ASK_NEW = "Creating a new encrypted token store at {path}\n\nNew store passphrase"
ASK_AGAIN = "Repeat the new passphrase"
EMPTY = "The passphrase must not be empty"
MISMATCH = "The two passphrases do not match"

# Held while a dialog is open, the window passes its own so nothing else runs behind the dialog
type Guard = Callable[[], AbstractContextManager[None]]


# One token store for the whole window, so its passphrase is asked for once.
# Call it from the Tk thread only: it may show dialogs.
class TokenAccess:
    def __init__(self, parent: tk.Misc, guard: Guard = nullcontext) -> None:
        self.parent: tk.Misc = parent
        self.guard: Guard = guard
        self._store: TokenStore | None = None

    # The unlocked store, or None when the prompt was cancelled or the backend failed
    def store(self) -> TokenStore | None:
        try:
            store = self.opened()
        except AuthError as e:
            with self.guard():
                messagebox.showerror(TITLE, scrub(str(e)), parent=self.parent)

            return None

        if isinstance(store, EncryptedFileStore) and store.locked and not self._unlock(store):
            # Nothing kept, so the next use opens the store and asks again
            self._store = None
            return None

        return store

    # The configured store without asking for anything, an encrypted one may still be locked
    def opened(self) -> TokenStore:
        # Opened once: every open of a locked OS keyring can show its unlock prompt
        if self._store is None:
            self._store = open_store()

        return self._store

    # After the backend changed, the next use opens the store again
    def forget(self) -> None:
        self._store = None

    def _unlock(self, store: EncryptedFileStore) -> bool:
        problem = ""

        while True:
            passphrase = self._ask(store, problem)

            if passphrase is None:
                return False

            try:
                store.unlock(passphrase)
            except AuthError as e:
                problem = scrub(str(e))
            else:
                return True

    def _ask(self, store: EncryptedFileStore, problem: str) -> str | None:
        new = not store.initialized

        while True:
            prompt = ASK_NEW.format(path=store.path) if new else ASK
            first = self._prompt(f"{problem}\n\n{prompt}" if problem else prompt)

            if first is None:
                return None

            if not first:
                problem = EMPTY
                continue

            if not new:
                return first

            second = self._prompt(ASK_AGAIN)

            if second is None:
                return None

            if first == second:
                return first

            problem = MISMATCH

    def _prompt(self, text: str) -> str | None:
        with self.guard():
            return simpledialog.askstring(TITLE, text, show="*", parent=self.parent)
