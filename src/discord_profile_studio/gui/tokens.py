import tkinter as tk
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from tkinter import messagebox

from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.auth.store import TokenStore, open_store
from discord_profile_studio.core.exceptions import AuthError, StudioError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components import prompt
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.errors import unexpected

TITLE = tr("Token store")
ASK = tr("Passphrase of the encrypted token store")
ASK_NEW = tr("Creating a new encrypted token store at {path}\n\nNew store passphrase")
ASK_AGAIN = tr("Repeat the new passphrase")
EMPTY = tr("The passphrase must not be empty")
MISMATCH = tr("The two passphrases do not match")

# Held while a dialog is open, the window passes its own so nothing else runs behind the dialog
type Guard = Callable[[], AbstractContextManager[None]]
type Opened = Callable[[TokenStore | Exception], None]
type Unlocked = Callable[[TokenStore | None], None]


def _describe(error: Exception) -> str:
    return scrub(str(error)) if isinstance(error, StudioError) else unexpected(error)


# One token store for the whole window, so its passphrase is asked for once.
# Call it from the Tk thread only: it may show dialogs, and answers there.
class TokenAccess:
    def __init__(self, parent: tk.Misc, guard: Guard = nullcontext) -> None:
        self.parent: tk.Misc = parent
        self.guard: Guard = guard
        self._store: TokenStore | None = None
        # Who waits for the open that runs, None while none runs
        self._waiting: list[Opened] | None = None
        # While those who waited are answered: a cancelled prompt counts for all of them
        self._answering: bool = False
        self._cancelled: bool = False
        # Raised by forget, so an open that started before it is not kept
        self._generation: int = 0
        self._watchers: list[Callable[[], None]] = []
        # The application whose bot token was found last, which the Widgets tab then offers to add
        self.found: str = ""

    # Hands over the unlocked store, or None when the prompt was cancelled or the backend failed
    def store(self, done: Unlocked) -> None:
        self.opened(lambda result: done(self._unlocked(result)))

    # Hands over the configured store without asking for anything, an encrypted one may still be
    # locked. Opened once, off the Tk thread: a locked OS keyring can wait on its unlock prompt.
    def opened(self, done: Opened) -> None:
        if self._store is not None:
            done(self._store)
        elif self._waiting is not None:
            self._waiting.append(done)
        else:
            self._waiting = [done]
            self._open()

    # After the backend changed, the next use opens the store again
    def forget(self) -> None:
        self._store = None
        self._generation += 1

    # Watchers hear when a section stored or removed a token
    def watch(self, watcher: Callable[[], None]) -> Callable[[], None]:
        self._watchers.append(watcher)

        return lambda: self._watchers.remove(watcher)

    def changed(self) -> None:
        for watcher in list(self._watchers):
            watcher()

    def _open(self) -> None:
        generation = self._generation

        def finished(result: TokenStore | Exception) -> None:
            # Forgotten meanwhile: the callers want the store as it is configured now
            if generation != self._generation:
                self._open()
                return

            waiting, self._waiting = self._waiting or [], None

            if not isinstance(result, Exception):
                self._store = result

            self._answering, self._cancelled = True, False
            # Every waiter runs, or a tab that waits for the store stays busy for good
            first: Exception | None = None

            for done in waiting:
                try:
                    done(result)
                except Exception as e:
                    first = first or e

            self._answering = False

            if self._cancelled:
                self._store = None

            if first is not None:
                raise first

        run_in_background(self.parent, open_store, finished, "dps-tokens")

    def _unlocked(self, result: TokenStore | Exception) -> TokenStore | None:
        if isinstance(result, Exception):
            with self.guard():
                messagebox.showerror(TITLE, _describe(result), parent=self.parent)

            return None

        if not isinstance(result, EncryptedFileStore) or not result.locked:
            return result

        if (self._answering and self._cancelled) or not self._unlock(result):
            self._cancelled = True

            # Nothing kept, so the next use opens the store and asks again
            if not self._answering:
                self._store = None

            return None

        return result

    def _unlock(self, store: EncryptedFileStore) -> bool:
        problem = ""

        while True:
            passphrase = self._ask(store, problem)

            if passphrase is None:
                return False

            result = self._derive(store, passphrase)

            if result is None:
                return True

            if not isinstance(result, AuthError):
                raise result

            problem = scrub(str(result))

    # The key takes a second or more on purpose, and the window goes on drawing meanwhile
    def _derive(self, store: EncryptedFileStore, passphrase: str) -> Exception | None:
        results: list[Exception | None] = []
        over = tk.BooleanVar(self.parent)

        def done(result: Exception | None) -> None:
            results.append(result)
            over.set(True)

        with self.guard():
            run_in_background(self.parent, lambda: store.unlock(passphrase), done, "dps-unlock")
            self.parent.wait_variable(over)

        return results[0]

    def _ask(self, store: EncryptedFileStore, problem: str) -> str | None:
        new = not store.initialized

        while True:
            text = ASK_NEW.format(path=store.path) if new else ASK
            first = self._prompt(f"{problem}\n\n{text}" if problem else text)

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
            return prompt.ask_secret(self.parent, TITLE, text)
