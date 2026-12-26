import gc
import json
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import final
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import httpx
import keyring.core
import pytest
from keyring.backend import KeyringBackend
from keyring.backends import fail
from keyring.errors import PasswordDeleteError
from pytest_mock import MockerFixture

from discord_profile_studio.auth import encrypted_store, store as store_module
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.keyring_store import INDEX_KEY, SERVICE, KeyringStore
from discord_profile_studio.auth.oauth import REVOKE_URL, TOKEN_URL
from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import AuthError, ConfigError
from discord_profile_studio.gui import tokens as tokens_module
from discord_profile_studio.gui.components import prompt
from discord_profile_studio.gui.editor import find_form as find_module
from discord_profile_studio.gui.editor.account_dialogs import (
    BUSY_EVENT,
    SignInForm,
    SignOutForm,
)
from discord_profile_studio.gui.editor.find_form import FindForm
from discord_profile_studio.gui.editor.panel import EditorPanel
from discord_profile_studio.gui.editor.sections import account as account_module
from discord_profile_studio.gui.editor.sections.account import (
    FIND,
    LOCKED,
    SIGN_IN,
    AccountSection,
)
from discord_profile_studio.gui.editor.sections.widgets import WidgetsSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.widgets.api import API, token_account
from tests.conftest import WIDGET_APP, FakeDiscord
from tests.unit.test_find import APP, bot_token

pytestmark = pytest.mark.gui

ACCESS = "aBcDeFgHiJkLmNoPqRsTuVwXyZ012345"
OLD_ACCESS = "zYxWvUtSrQpOnMlKjIhGfEdCbA987654"
BOT = "bot-secret-token-wxyz"
CLIENT_ID = "123456789012345678"
CLIENT_SECRET = "vErYs3cr3tCl13ntS3cr3t"
CODE = "n0tAr3alC0de"
PASSPHRASE = "correct horse battery staple"
NOW = datetime.now(UTC)


@final
class MemoryKeyring(KeyringBackend):
    priority = 1  # pyright: ignore[reportAssignmentType]

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.entries:
            raise PasswordDeleteError(username)

        del self.entries[(service, username)]


@final
class Poster:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, *, data: dict[str, str], **_: object) -> httpx.Response:
        self.calls.append((url, data))
        payload = {"access_token": ACCESS, "refresh_token": "r" * 30, "expires_in": 604800}
        body = {"error": "invalid_grant"} if self.status >= 400 else payload | {"scope": "identify"}

        return httpx.Response(self.status, json=body, request=httpx.Request("POST", url))


@pytest.fixture(autouse=True)
def tk_garbage() -> Iterator[None]:
    gc.collect()
    gc.disable()
    yield
    gc.enable()
    gc.collect()


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(keyring.core, "_keyring_backend", fail.Keyring())
    monkeypatch.setattr(store_module, "token_file", lambda: tmp_path / "tokens.enc")
    monkeypatch.setattr(account_module, "token_file", lambda: tmp_path / "tokens.enc")
    monkeypatch.setattr(config, "settings_file", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(encrypted_store, "KDF_ITERATIONS", 1_000)

    def offline(url: str, **_: object) -> httpx.Response:
        msg = f"unexpected request to {url}"
        raise AssertionError(msg)

    monkeypatch.setattr(httpx, "post", offline)
    browser = MagicMock(return_value=True)
    monkeypatch.setattr(webbrowser, "open", browser)
    return browser


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> MemoryKeyring:
    memory = MemoryKeyring()
    monkeypatch.setattr(keyring.core, "_keyring_backend", memory)
    return memory


@pytest.fixture
def keyring_store(vault: MemoryKeyring) -> KeyringStore:
    assert vault is keyring.core.get_keyring()
    store = KeyringStore()
    store.set(
        "main",
        Token(TokenKind.OAUTH, ACCESS, "r" * 30, ["identify", "rpc"], NOW + timedelta(days=6)),
    )
    store.set(
        "old", Token(TokenKind.OAUTH, OLD_ACCESS, "s" * 30, ["identify"], NOW - timedelta(days=2))
    )
    store.set(token_account(WIDGET_APP), Token(TokenKind.BOT, BOT))
    return store


@pytest.fixture
def poster(monkeypatch: pytest.MonkeyPatch) -> Poster:
    recorder = Poster()
    monkeypatch.setattr(httpx, "post", recorder)
    return recorder


@pytest.fixture
def section(root: tk.Tk, state: AppState) -> Iterator[AccountSection]:
    section = AccountSection(root, state)
    section.build()
    section.build_aside(root)
    yield section
    settle(root, section)


def wait(root: tk.Misc, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5

    while not condition():
        assert time.monotonic() < deadline, "the background call never finished"
        root.update()
        time.sleep(0.01)


def settle(root: tk.Tk, section: AccountSection) -> None:
    wait(root, lambda: not section.busy)


def loaded(root: tk.Tk, section: AccountSection) -> list[str]:
    section.refresh()
    settle(root, section)
    return rows(section)


def opened(root: tk.Tk, section: AccountSection) -> TokenStore | Exception:
    found: list[TokenStore | Exception] = []
    section.tokens.opened(found.append)
    wait(root, lambda: bool(found))
    return found[0]


def rows(section: AccountSection) -> list[str]:
    return [item.key for item in section.rail.items if item.key not in {SIGN_IN, FIND}]


def facts(section: AccountSection, account: str) -> dict[str, str]:
    section.open_page(account)
    return {name: value.get() for name, value in section.facts.items() if value.get()}


def form_of[T](section: AccountSection, kind: type[T]) -> T:
    assert isinstance(section.form, kind)
    return section.form


def finished(root: tk.Tk, form: SignInForm | SignOutForm) -> None:
    wait(root, lambda: not form.winfo_exists() or not form.busy)


def entries(widget: tk.Misc) -> list[ttk.Entry]:
    found = [widget] if isinstance(widget, ttk.Entry) else []
    return found + [entry for child in widget.winfo_children() for entry in entries(child)]


def save_backend(name: str) -> None:
    config.save(Settings(token_backend=name))


def test_build_read_and_write_leave_the_store_alone(
    root: tk.Tk, state: AppState, monkeypatch: pytest.MonkeyPatch
):
    touched: list[str] = []
    monkeypatch.setattr(tokens_module, "open_store", lambda: touched.append("open"))
    monkeypatch.setattr(account_module, "availability", lambda: touched.append("availability"))

    section = AccountSection(root, state)
    section.build()
    section.read()
    section.write()
    root.update()

    assert touched == []
    assert state.dirty is False


@pytest.mark.usefixtures("keyring_store")
def test_lists_every_token_masked(root: tk.Tk, section: AccountSection):
    bot = token_account(WIDGET_APP)

    assert loaded(root, section) == ["main", "old", bot]

    shown = [facts(section, account) for account in ("main", "old", bot)]
    assert [fact["Kind"] for fact in shown] == ["oauth", "oauth", "widget bot"]
    assert shown[0]["Scopes"] == "identify rpc"
    assert shown[0]["Access token"] == "********2345"
    assert shown[2]["Expires"] == "never"
    assert shown[2]["Application"] == WIDGET_APP
    assert section.status.get() == "3 token(s) in the keyring backend"
    visible = f"{shown} {section.rail.items}"
    assert all(secret not in visible for secret in (ACCESS, OLD_ACCESS, BOT))


@pytest.mark.usefixtures("keyring_store")
def test_the_rail_groups_accounts_and_widget_bots_around_sign_in(
    root: tk.Tk, section: AccountSection
):
    loaded(root, section)

    assert [(item.group, item.title) for item in section.rail.items] == [
        ("Accounts", "main"),
        ("Accounts", "old"),
        ("Accounts", "Sign in"),
        ("Accounts", "Find"),
        ("Widget bots", "Stats"),
    ]
    assert section.rail.selected == "main"


@pytest.mark.usefixtures("keyring_store")
def test_works_without_an_aside(root: tk.Tk, state: AppState):
    section = AccountSection(root, state)
    section.build()

    assert len(loaded(root, section)) == 3

    section.backend.set("encrypted-file")
    section.use_backend()
    settle(root, section)

    assert section.status.get() == "The token backend is now encrypted-file"


@pytest.mark.usefixtures("keyring_store")
def test_later_refreshes_reuse_the_opened_store(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    opened: list[KeyringStore] = []

    def counting() -> KeyringStore:
        opened.append(KeyringStore())
        return opened[-1]

    monkeypatch.setattr(tokens_module, "open_store", counting)
    loaded(root, section)
    loaded(root, section)

    assert len(opened) == 1


@pytest.mark.usefixtures("keyring_store")
def test_a_failed_load_says_why_and_opens_the_store_again_next_time(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    def broken(_store: KeyringStore) -> list[str]:
        msg = f"Could not read from the keyring: token={ACCESS}"
        raise AuthError(msg)

    loaded(root, section)
    first = opened(root, section)
    monkeypatch.setattr(KeyringStore, "accounts", broken)

    assert loaded(root, section) == []
    assert section.status.get().startswith("Could not read from the keyring")
    assert ACCESS not in section.status.get()
    assert opened(root, section) is not first


@pytest.mark.usefixtures("keyring_store")
@pytest.mark.parametrize("settings", ['{"token_backend": "floppy"}', "{broken"])
def test_broken_settings_still_list_the_tokens(
    root: tk.Tk, section: AccountSection, tmp_path: Path, settings: str
):
    (tmp_path / "settings.json").write_text(settings, encoding="utf-8")

    assert len(loaded(root, section)) == 3
    assert section.backend_info.get().startswith("In use: keyring")

    if settings == "{broken":
        assert section.status.get().startswith("Could not read the settings at")


@pytest.mark.usefixtures("keyring_store")
def test_a_store_that_does_not_open_can_be_tried_again(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    def broken() -> TokenStore:
        msg = f"The keyring is locked: token={ACCESS}"
        raise AuthError(msg)

    with monkeypatch.context() as patch:
        patch.setattr(tokens_module, "open_store", broken)
        assert loaded(root, section) == []

    assert section.home_title.get() == "Token store cannot be read"
    assert section.status.get().startswith("The keyring is locked")
    assert ACCESS not in section.status.get()

    section.retry_button.invoke()
    settle(root, section)

    assert len(rows(section)) == 3


@pytest.mark.usefixtures("keyring_store")
def test_a_slow_older_listing_never_replaces_a_newer_one(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    gate, late = threading.Event(), threading.Event()
    listed = KeyringStore.accounts
    calls: list[KeyringStore] = []

    def accounts(store: KeyringStore) -> list[str]:
        calls.append(store)

        if len(calls) > 1:
            return listed(store)

        gate.wait(5)
        late.set()
        return ["old"]

    monkeypatch.setattr(KeyringStore, "accounts", accounts)
    section.refresh()
    wait(root, lambda: len(calls) == 1)
    section.refresh()
    wait(root, lambda: len(rows(section)) == 3)

    gate.set()
    assert late.wait(5)
    stop = time.monotonic() + 0.3

    while time.monotonic() < stop:
        root.update()
        time.sleep(0.01)

    assert len(rows(section)) == 3


@pytest.mark.usefixtures("keyring_store")
def test_marks_an_expired_token(root: tk.Tk, section: AccountSection):
    loaded(root, section)

    assert facts(section, "old")["Expires"].endswith("(expired)")
    assert "no longer accepts" in section.advice.get()
    assert "expired" not in facts(section, "main")["Expires"]
    assert [item.key for item in section.rail.items if item.problem] == ["old"]


@pytest.mark.usefixtures("keyring_store")
def test_a_widget_of_an_unknown_favourite_still_reads_as_its_application(
    root: tk.Tk, section: AccountSection, state: AppState
):
    state.current.widgets = []

    loaded(root, section)

    assert (section.rail.items[-1].title, section.rail.items[-1].summary) == ("Widget", WIDGET_APP)


@pytest.mark.usefixtures("keyring_store")
def test_shows_the_backend_in_use_and_the_available_ones(root: tk.Tk, section: AccountSection):
    loaded(root, section)

    assert section.backend.get() == "keyring"
    assert section.backend_info.get().startswith(
        "In use: keyring. Available: keyring, encrypted-file."
    )


def test_an_index_entry_without_a_token_is_skipped(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring
):
    vault.entries[(SERVICE, INDEX_KEY)] = json.dumps(["ghost"])

    assert loaded(root, section) == []
    assert section.status.get() == "No accounts are stored in the keyring backend"


def test_an_unreadable_token_is_listed_with_its_problem(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore, vault: MemoryKeyring
):
    assert keyring_store
    vault.entries[(SERVICE, "main")] = "{broken"

    assert loaded(root, section)[0] == "main"
    assert facts(section, "main") == {"Expires": "unreadable"}
    assert section.rail.items[0].problem
    assert "could not be read" in section.status.get()
    assert section.advice.get().partition("\n")[0] in section.status.get()


@pytest.mark.usefixtures("keyring_store")
def test_the_tab_loads_when_it_is_first_shown(root: tk.Tk, section: AccountSection):
    root.deiconify()
    section.pack()

    wait(root, lambda: len(rows(section)) == 3)


def test_an_empty_encrypted_store_asks_for_nothing(
    root: tk.Tk, section: AccountSection, mocker: MockerFixture
):
    ask = mocker.patch.object(prompt, "ask_secret")

    assert loaded(root, section) == []
    assert ask.call_count == 0
    assert section.status.get() == "No accounts are stored in the encrypted-file backend"


def test_a_locked_store_stays_locked_until_asked_again(
    root: tk.Tk, section: AccountSection, tmp_path: Path, mocker: MockerFixture
):
    EncryptedFileStore(tmp_path / "tokens.enc", PASSPHRASE).set("main", Token(access_token=ACCESS))
    ask = mocker.patch.object(prompt, "ask_secret", return_value=None)
    root.deiconify()
    section.pack()
    wait(root, lambda: section.status.get() == LOCKED)

    section.pack_forget()
    root.update()
    section.pack()
    root.update()
    settle(root, section)

    assert ask.call_count == 1
    assert section.refresh_button.cget("text") == "Unlock..."
    assert "(locked)" in section.backend_info.get()

    ask.return_value = PASSPHRASE
    section.refresh()
    settle(root, section)

    assert rows(section) == ["main"]
    assert section.refresh_button.cget("text") == "Refresh"


def test_switching_the_backend_saves_it_and_reopens_the_store(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring
):
    assert vault
    loaded(root, section)
    section.backend.set("encrypted-file")

    section.use_backend()
    settle(root, section)

    assert config.load().token_backend == "encrypted-file"
    assert isinstance(opened(root, section), EncryptedFileStore)
    assert section.status.get() == "The token backend is now encrypted-file"


@pytest.mark.usefixtures("keyring_store")
def test_the_tab_waits_for_a_slow_store_without_blocking_the_window(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    gate = threading.Event()
    threads: list[threading.Thread] = []

    def slow() -> KeyringStore:
        threads.append(threading.current_thread())
        gate.wait(5)
        return KeyringStore()

    monkeypatch.setattr(tokens_module, "open_store", slow)

    section.refresh()
    root.update()

    assert section.refresh_button.instate(["disabled"])
    assert section.status.get() == "Reading the token store..."

    gate.set()
    settle(root, section)

    assert len(rows(section)) == 3
    assert threads[0] is not threading.main_thread()


def test_switching_the_backend_opens_it_off_the_tk_thread(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
):
    assert vault
    threads: list[threading.Thread] = []
    real = store_module.open_store

    def recording(name: str) -> TokenStore:
        threads.append(threading.current_thread())
        return real(name)

    monkeypatch.setattr(account_module, "open_store", recording)
    section.backend.set("encrypted-file")

    section.use_backend()
    settle(root, section)

    assert threads
    assert threading.main_thread() not in threads


def test_an_unavailable_keyring_is_refused_like_the_cli(root: tk.Tk, section: AccountSection):
    save_backend("encrypted-file")
    section.backend.set("keyring")

    section.use_backend()
    settle(root, section)

    assert "keyring is not available" in section.status.get()
    assert config.load().token_backend == "encrypted-file"


@pytest.mark.usefixtures("keyring_store")
def test_the_buttons_follow_the_selection(root: tk.Tk, section: AccountSection):
    loaded(root, section)

    section.open_page("main")
    assert section.sign_out_button.instate(["!disabled"])
    assert section.remove_button.instate(["disabled"])

    section.open_page(token_account(WIDGET_APP))
    assert section.sign_out_button.instate(["disabled"])
    assert section.remove_button.instate(["!disabled"])


# A real question would wait for an answer for good
@pytest.fixture(autouse=True)
def yes(mocker: MockerFixture) -> None:
    mocker.patch.object(account_module.messagebox, "askyesno", return_value=True)


def open_sign_in(section: AccountSection) -> SignInForm:
    section.sign_in()
    wait(section, lambda: section.form is not None)
    form = form_of(section, SignInForm)
    form.account.set("laptop")
    form.client_id.set(CLIENT_ID)
    form.client_secret.set(CLIENT_SECRET)
    return form


def test_sign_in_stores_the_exchanged_token(
    root: tk.Tk,
    section: AccountSection,
    keyring_store: KeyringStore,
    poster: Poster,
    isolated: MagicMock,
):
    form = open_sign_in(section)

    form.open_browser()
    url = str(isolated.call_args.args[0])
    query = parse_qs(urlparse(url).query)
    assert query["client_id"] == [CLIENT_ID]
    assert form.link.get() == url

    form.answer.set(f"{form.redirect_uri.get()}?code={CODE}&state={query['state'][0]}")
    form.submit()
    finished(root, form)
    settle(root, section)

    assert not form.winfo_exists()
    assert poster.calls[0][0] == TOKEN_URL
    assert poster.calls[0][1]["code"] == CODE
    assert keyring_store.get("laptop").access_token == ACCESS
    assert section.status.get() == "Stored a token for 'laptop' in the keyring backend"
    assert section.rail.selected == "laptop"


@pytest.mark.usefixtures("keyring_store")
def test_sign_in_keeps_the_form_open_when_discord_refuses(
    root: tk.Tk, section: AccountSection, poster: Poster
):
    poster.status = 400
    form = open_sign_in(section)
    form.open_browser()
    form.answer.set(CODE)

    form.submit()
    finished(root, form)

    assert form.winfo_exists()
    assert form.status.get().startswith("Discord rejected the request: 400")
    assert form.sign_in_button.instate(["!disabled"])


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("account", "", "Enter a name for the account"),
        ("account", "widget:1", "kept for widget bot tokens"),
        ("client_secret", "", "client secret"),
        ("client_id", "999", "Open the sign-in page first"),
        ("redirect_uri", "http://127.0.0.1:1/other", "Open the sign-in page first"),
        ("scopes", "identify", "Open the sign-in page first"),
        ("answer", f"http://127.0.0.1:6420/callback?code={CODE}&state=x", "state"),
    ],
)
@pytest.mark.usefixtures("vault")
def test_sign_in_checks_its_fields_before_calling_discord(
    section: AccountSection, name: str, value: str, message: str
):
    form = open_sign_in(section)
    form.open_browser()
    form.answer.set(CODE)

    variable: tk.StringVar = getattr(form, name)
    variable.set(value)
    form.submit()

    assert message in form.status.get()
    assert not form.busy


@pytest.mark.usefixtures("keyring_store")
def test_an_unexpected_sign_in_error_names_only_its_kind(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    def broken(*_: object, **__: object) -> httpx.Response:
        msg = f"cannot send {CLIENT_SECRET}"
        raise RuntimeError(msg)

    monkeypatch.setattr(httpx, "post", broken)
    form = open_sign_in(section)
    form.open_browser()
    form.answer.set(CODE)

    form.submit()
    finished(root, form)

    assert form.status.get() == "Unexpected error: RuntimeError"
    assert form.sign_in_button.instate(["!disabled"])


@pytest.mark.usefixtures("keyring_store")
def test_the_sign_in_page_can_be_copied_when_no_browser_opens(
    root: tk.Tk, section: AccountSection, isolated: MagicMock, monkeypatch: pytest.MonkeyPatch
):
    copied: list[str] = []
    monkeypatch.setattr(SignInForm, "clipboard_clear", lambda _: copied.clear())
    monkeypatch.setattr(SignInForm, "clipboard_append", lambda _, text: copied.append(text))
    isolated.return_value = False
    section.open_page(SIGN_IN)
    wait(root, lambda: section.form is not None)
    form = form_of(section, SignInForm)
    form.client_id.set(CLIENT_ID)

    form.copy_link()
    assert copied == []

    form.open_browser()
    form.copy_link()

    assert form.status.get().startswith("Could not open a browser")
    assert copied == [str(isolated.call_args.args[0])]


@pytest.mark.usefixtures("vault")
def test_sign_in_never_shows_the_secret_or_the_code(section: AccountSection):
    form = open_sign_in(section)

    masked = {str(e.cget("textvariable")) for e in entries(form) if e.cget("show") == "*"}

    assert masked == {str(form.client_secret), str(form.answer)}


@pytest.fixture
def done() -> MagicMock:
    return MagicMock()


@pytest.fixture
def cancelled() -> MagicMock:
    return MagicMock()


@pytest.fixture
def sign_in_form(
    root: tk.Tk, keyring_store: KeyringStore, done: MagicMock, cancelled: MagicMock
) -> SignInForm:
    form = SignInForm(ttk.Frame(root), keyring_store, done, cancelled, CLIENT_ID)
    form.build()
    form.account.set("laptop")
    form.client_secret.set(CLIENT_SECRET)
    form.open_browser()
    form.answer.set(CODE)
    # Aqua sends no event to a widget that was never on the screen, unless it has an ID
    form.winfo_id()
    return form


def left_behind(form: SignInForm) -> list[str]:
    return [form.client_secret.get(), form.answer.get(), form.link.get(), form.expected_state]


def test_a_cancelled_sign_in_form_empties_its_secrets(
    sign_in_form: SignInForm, done: MagicMock, cancelled: MagicMock
):
    sign_in_form.cancel()

    assert left_behind(sign_in_form) == ["", "", "", ""]
    assert not sign_in_form.winfo_exists()
    cancelled.assert_called_once_with()
    done.assert_not_called()


def test_a_sign_in_form_empties_its_secrets_when_its_page_goes_away(sign_in_form: SignInForm):
    sign_in_form.master.destroy()

    assert left_behind(sign_in_form) == ["", "", "", ""]


@pytest.mark.usefixtures("poster")
def test_a_finished_sign_in_form_empties_its_secrets_before_it_reports(
    root: tk.Tk, sign_in_form: SignInForm, done: MagicMock, cancelled: MagicMock
):
    seen: list[list[str]] = []
    done.side_effect = lambda *_: seen.append(left_behind(sign_in_form))

    sign_in_form.submit()
    wait(root, lambda: done.called)

    assert seen == [["", "", "", ""]]
    done.assert_called_once_with("Stored a token for 'laptop' in the keyring backend", CLIENT_ID)
    cancelled.assert_not_called()


def test_a_form_reports_when_it_is_busy_and_refuses_to_cancel(
    root: tk.Tk, sign_in_form: SignInForm, cancelled: MagicMock, poster: Poster
):
    poster.status = 400
    changes: list[bool] = []
    sign_in_form.bind(BUSY_EVENT, lambda _: changes.append(sign_in_form.busy))

    sign_in_form.submit()
    sign_in_form.cancel()

    assert changes == [True]
    assert sign_in_form.winfo_exists()
    cancelled.assert_not_called()

    wait(root, lambda: not sign_in_form.busy)
    assert changes == [True, False]


def test_sign_out_asks_for_the_client_only_to_revoke(root: tk.Tk, keyring_store: KeyringStore):
    form = SignOutForm(root, keyring_store, "main", MagicMock(), MagicMock())
    form.build()
    assert not form.credentials.winfo_manager()

    form.check.invoke()
    assert form.credentials.winfo_manager()
    assert [e.cget("show") for e in entries(form.credentials)] == ["", "*"]

    form.client_secret.set(CLIENT_SECRET)
    form.check.invoke()
    assert not form.credentials.winfo_manager()

    form.cancel()
    assert not form.client_secret.get()


def test_a_cancelled_passphrase_opens_no_sign_in_form(
    root: tk.Tk, section: AccountSection, tmp_path: Path, mocker: MockerFixture
):
    EncryptedFileStore(tmp_path / "tokens.enc", PASSPHRASE).set("main", Token(access_token=ACCESS))
    mocker.patch.object(prompt, "ask_secret", return_value=None)

    section.sign_in()
    settle(root, section)

    assert section.form is None
    assert section.status.get() == LOCKED


@pytest.mark.usefixtures("keyring_store")
def test_a_busy_form_cannot_be_left(
    root: tk.Tk, section: AccountSection, poster: Poster, monkeypatch: pytest.MonkeyPatch
):
    gate = threading.Event()

    def slow(url: str, *, data: dict[str, str], **_: object) -> httpx.Response:
        gate.wait(5)
        return poster(url, data=data)

    monkeypatch.setattr(httpx, "post", slow)
    form = open_sign_in(section)
    form.open_browser()
    form.answer.set(CODE)
    form.submit()

    form.cancel()
    section.open_page("main")
    root.update()
    assert form.winfo_exists()
    assert section.rail.locked
    assert section.rail.selected == SIGN_IN
    assert section.use_button.instate(["disabled"])

    gate.set()
    finished(root, form)
    settle(root, section)
    assert not form.winfo_exists()
    assert not section.rail.locked


@pytest.mark.usefixtures("keyring_store")
def test_a_typed_secret_does_not_go_without_a_question(
    root: tk.Tk, section: AccountSection, mocker: MockerFixture
):
    settle(root, section)
    section.sign_in()
    settle(root, section)
    form = section.form
    assert isinstance(form, SignInForm)
    ask = mocker.patch.object(account_module.messagebox, "askyesno", return_value=False)
    assert section.may_leave()
    ask.assert_not_called()

    form.client_secret.set(CLIENT_SECRET)
    backend = section.backend.get()
    section.use_backend()
    section.find()

    assert ask.call_count == 2
    assert section.form is form
    assert form.client_secret.get() == CLIENT_SECRET
    assert section.backend.get() == backend

    ask.return_value = True
    section.find()
    assert not isinstance(section.form, SignInForm)


@pytest.mark.usefixtures("keyring_store")
def test_another_page_closes_the_sign_in_form_and_empties_it(root: tk.Tk, section: AccountSection):
    loaded(root, section)
    form = open_sign_in(section)

    section.open_page("old")

    assert not form.winfo_exists()
    assert not form.client_secret.get()
    assert section.form is None
    assert section.rail.selected == "old"


@pytest.mark.usefixtures("keyring_store")
def test_a_cancelled_sign_out_shows_the_token_again(root: tk.Tk, section: AccountSection):
    loaded(root, section)
    section.open_page("old")
    section.sign_out()

    form_of(section, SignOutForm).cancel()

    assert section.rail.selected == "old"
    assert section.details.winfo_manager()


def shown_low(root: tk.Tk, section: AccountSection) -> None:
    root.geometry("560x260")
    root.deiconify()
    section.pack(fill="both", expand=True)
    root.update()
    settle(root, section)
    root.update()


def in_view(section: AccountSection, widget: tk.Misc) -> bool:
    canvas = section.scroll.canvas
    top = widget.winfo_rooty() - canvas.winfo_rooty()
    return top >= 0 and top + widget.winfo_height() <= canvas.winfo_height()


@pytest.mark.usefixtures("keyring_store")
@pytest.mark.parametrize("client_id", ["", CLIENT_ID])
def test_a_sign_in_message_scrolls_into_view_in_a_low_window(
    root: tk.Tk, section: AccountSection, isolated: MagicMock, client_id: str
):
    isolated.return_value = False
    shown_low(root, section)
    form = open_sign_in(section)
    form.client_id.set(client_id)
    root.update()
    assert not in_view(section, form.message)

    form.open_button.invoke()
    root.update()

    assert form.status.get()
    assert in_view(section, form.message)

    form.first.event_generate("<FocusIn>")
    root.update()
    assert in_view(section, form.message)


@pytest.mark.usefixtures("keyring_store")
def test_a_sign_out_message_scrolls_into_view_in_a_low_window(root: tk.Tk, section: AccountSection):
    shown_low(root, section)
    root.geometry("560x160")
    section.sign_out()
    form = form_of(section, SignOutForm)
    form.check.invoke()
    root.update()
    section.scroll.canvas.yview_moveto(0)
    root.update()
    assert not in_view(section, form.message)

    form.submit()
    root.update()

    assert form.status.get()
    assert in_view(section, form.message)


@pytest.mark.usefixtures("keyring_store")
def test_the_focused_sign_out_button_scrolls_into_view_in_a_low_window(
    root: tk.Tk, section: AccountSection
):
    shown_low(root, section)
    section.open_page("old")
    root.update()
    assert not in_view(section, section.sign_out_button)

    section.sign_out_button.focus_force()
    root.update()

    assert in_view(section, section.sign_out_button)


@pytest.mark.usefixtures("keyring_store")
def test_a_cancelled_sign_in_reopens_the_page_before_it_and_focuses_the_rail(
    root: tk.Tk, section: AccountSection
):
    shown_low(root, section)
    section.open_page("old")
    form = open_sign_in(section)
    root.update()

    form.cancel()

    assert section.rail.selected == "old"
    assert section.focus_lastfor() is section.rail.canvas


def test_a_cancelled_sign_in_opens_the_first_account_when_the_page_before_it_is_gone(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore
):
    loaded(root, section)
    section.open_page("old")
    form = open_sign_in(section)
    keyring_store.delete("old")
    loaded(root, section)

    form.cancel()

    assert section.rail.selected == "main"


@pytest.mark.usefixtures("keyring_store")
@pytest.mark.parametrize("fails_first", [True, False])
def test_a_form_submitted_during_a_backend_switch_closes_when_its_job_fails(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch, *, fails_first: bool
):
    sign_in, reading = threading.Event(), threading.Event()
    listed = account_module.availability

    def refused(url: str, **_: object) -> httpx.Response:
        sign_in.wait(5)
        return httpx.Response(400, json={}, request=httpx.Request("POST", url))

    def slow() -> dict[str, bool]:
        reading.wait(5)
        return listed()

    loaded(root, section)
    form = open_sign_in(section)
    form.open_browser()
    form.answer.set(CODE)
    monkeypatch.setattr(httpx, "post", refused)
    monkeypatch.setattr(account_module, "availability", slow)
    section.backend.set("encrypted-file")

    section.use_backend()
    form.submit()
    wait(root, lambda: section.status.get() == "Reading the token store...")
    assert form.winfo_exists()

    first, second = (sign_in, reading) if fails_first else (reading, sign_in)
    first.set()
    wait(root, lambda: section.form is None if fails_first else not section.busy)
    second.set()
    wait(root, lambda: section.form is None and not section.busy)

    assert not form.winfo_exists()
    assert left_behind(form) == ["", "", "", ""]
    assert section.status.get().startswith("Discord rejected the request: 400")
    assert not section.rail.locked


@pytest.mark.usefixtures("keyring_store")
def test_a_refresh_keeps_the_open_form(root: tk.Tk, section: AccountSection):
    loaded(root, section)
    form = open_sign_in(section)

    loaded(root, section)

    assert section.form is form
    assert form.client_secret.get() == CLIENT_SECRET


@pytest.mark.usefixtures("keyring_store")
def test_switching_the_backend_closes_a_form_of_the_old_store(root: tk.Tk, section: AccountSection):
    loaded(root, section)
    form = open_sign_in(section)
    section.backend.set("encrypted-file")

    section.use_backend()
    settle(root, section)

    assert not form.winfo_exists()
    assert section.home.winfo_manager()


@pytest.mark.usefixtures("vault")
def test_a_second_sign_in_keeps_the_open_form(section: AccountSection):
    first = open_sign_in(section)

    section.sign_in()

    assert section.form is first


def test_sign_out_removes_the_token(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore
):
    shown_low(root, section)
    section.open_page("main")

    section.sign_out()
    form = form_of(section, SignOutForm)
    root.update()
    form.submit()
    finished(root, form)
    settle(root, section)

    assert "main" not in keyring_store.accounts()
    assert section.status.get() == "Removed the token for 'main' from the keyring backend"
    assert section.focus_lastfor() is section.rail.canvas


def test_sign_out_can_revoke_first(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore, poster: Poster
):
    loaded(root, section)
    section.open_page("main")
    section.sign_out()
    form = form_of(section, SignOutForm)
    form.revoke.set(True)
    form.client_id.set(CLIENT_ID)
    form.client_secret.set(CLIENT_SECRET)

    form.submit()
    finished(root, form)

    assert poster.calls == [
        (
            REVOKE_URL,
            {
                "token": ACCESS,
                "token_type_hint": "access_token",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )
    ]
    assert "main" not in keyring_store.accounts()


def test_a_failed_revoke_keeps_the_token(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore, poster: Poster
):
    poster.status = 400
    loaded(root, section)
    section.open_page("main")
    section.sign_out()
    form = form_of(section, SignOutForm)
    form.revoke.set(True)
    form.client_id.set(CLIENT_ID)
    form.client_secret.set(CLIENT_SECRET)

    form.submit()
    finished(root, form)

    assert form.winfo_exists()
    assert "Discord rejected the request" in form.status.get()
    assert "main" in keyring_store.accounts()


@pytest.mark.usefixtures("keyring_store")
def test_revoking_needs_the_client_credentials(root: tk.Tk, section: AccountSection):
    loaded(root, section)
    section.open_page("main")
    section.sign_out()
    form = form_of(section, SignOutForm)
    form.revoke.set(True)

    form.submit()

    assert "client ID and secret" in form.status.get()


@pytest.mark.parametrize("record", ['{"kind": "bot", "access_token": "x"}', "{broken"])
def test_a_token_without_oauth_signs_out_after_a_yes(
    root: tk.Tk,
    section: AccountSection,
    vault: MemoryKeyring,
    mocker: MockerFixture,
    record: str,
):
    KeyringStore().set("legacy", Token(access_token=ACCESS))
    vault.entries[(SERVICE, "legacy")] = record
    asked = mocker.patch.object(messagebox, "askyesno", return_value=True)
    loaded(root, section)
    section.open_page("legacy")

    section.sign_out()
    settle(root, section)

    assert asked.call_count == 1
    assert section.form is None
    assert KeyringStore().accounts() == []


def test_remove_drops_a_widget_bot_token(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore, mocker: MockerFixture
):
    mocker.patch.object(messagebox, "askyesno", return_value=True)
    loaded(root, section)
    section.open_page(token_account(WIDGET_APP))

    section.remove()
    settle(root, section)

    assert token_account(WIDGET_APP) not in keyring_store.accounts()
    assert section.status.get() == f"Removed the bot token of Stats ({WIDGET_APP})"


def test_remove_can_be_called_off(
    root: tk.Tk, section: AccountSection, keyring_store: KeyringStore, mocker: MockerFixture
):
    mocker.patch.object(messagebox, "askyesno", return_value=False)
    loaded(root, section)
    section.open_page(token_account(WIDGET_APP))

    section.remove()
    root.update()

    assert token_account(WIDGET_APP) in keyring_store.accounts()


@pytest.mark.usefixtures("keyring_store")
@pytest.mark.parametrize("account", ["legacy", token_account(WIDGET_APP)])
def test_every_question_is_held_open_by_the_guard(
    root: tk.Tk, state: AppState, mocker: MockerFixture, account: str
):
    KeyringStore().set("legacy", Token(TokenKind.BOT, ACCESS))
    guard = MagicMock()
    seen: list[tuple[int, int]] = []

    def answer(*_: object, **__: object) -> bool:
        context = guard.return_value
        seen.append((context.__enter__.call_count, context.__exit__.call_count))
        return False

    mocker.patch.object(messagebox, "askyesno", side_effect=answer)
    section = AccountSection(root, state, guard=guard)
    section.build()
    loaded(root, section)
    section.open_page(account)

    (section.sign_out if account == "legacy" else section.remove)()

    assert seen == [(1, 0)]
    assert guard.return_value.__exit__.call_count == 1


def test_the_editor_lists_the_account_tab_last(root: tk.Tk, state: AppState):
    panel = EditorPanel(root, state)
    panel.build()

    assert list(panel.sections) == [Section.RPC, Section.WIDGETS, Section.ACCOUNT]
    assert panel.sections[Section.ACCOUNT].tokens is panel.tokens


def editor(root: tk.Tk, state: AppState) -> tuple[AccountSection, WidgetsSection]:
    panel = EditorPanel(root, state)
    panel.build()
    account = panel.sections[Section.ACCOUNT]
    widgets = panel.sections[Section.WIDGETS]
    assert isinstance(account, AccountSection)
    assert isinstance(widgets, WidgetsSection)
    return account, widgets


def settled(root: tk.Tk, widgets: WidgetsSection) -> None:
    wait(root, lambda: not widgets.busy)


@pytest.mark.usefixtures("keyring_store", "discord")
def test_bot_tokens_changed_in_the_widgets_tab_show_in_the_account_tab(
    root: tk.Tk, state: AppState, mocker: MockerFixture
):
    mocker.patch.object(messagebox, "askyesno", return_value=True)
    mocker.patch.object(prompt, "ask_secret", return_value=BOT)
    account, widgets = editor(root, state)
    assert len(loaded(root, account)) == 3

    widgets.forget_token(0)
    settled(root, widgets)
    wait(root, lambda: len(rows(account)) == 2)

    widgets.replace_token(0)
    settled(root, widgets)
    wait(root, lambda: len(rows(account)) == 3)
    settle(root, account)


@pytest.mark.usefixtures("keyring_store")
def test_a_token_change_before_the_account_tab_was_shown_leaves_it_alone(
    root: tk.Tk, state: AppState, mocker: MockerFixture
):
    mocker.patch.object(messagebox, "askyesno", return_value=True)
    account, widgets = editor(root, state)

    widgets.forget_token(0)
    settled(root, widgets)
    root.update()

    assert rows(account) == []
    assert account.status.get() == ""


def test_a_closed_account_tab_stops_listening(root: tk.Tk, state: AppState):
    account, _ = editor(root, state)
    account.refresh()
    settle(root, account)
    tokens = account.tokens

    account.destroy()
    tokens.changed()


def test_the_backend_setting_is_saved_on_the_tk_thread(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    threads: list[threading.Thread] = []
    real = config.save

    def save(settings: Settings) -> None:
        threads.append(threading.current_thread())
        real(settings)

    monkeypatch.setattr(config, "save", save)
    section.backend.set("encrypted-file")
    section.use_backend()
    settle(root, section)

    assert threads == [threading.main_thread()]
    assert config.load().token_backend == "encrypted-file"


def test_a_backend_setting_that_cannot_be_saved_is_reported(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    def full(_: Settings) -> None:
        msg = "Could not write the settings"
        raise ConfigError(msg)

    monkeypatch.setattr(config, "save", full)
    section.backend.set("encrypted-file")
    section.use_backend()
    settle(root, section)

    assert section.status.get() == "Could not write the settings"


def test_a_setting_saved_while_the_backend_opens_is_kept(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
):
    assert vault
    gate = threading.Event()
    real = store_module.open_store

    def slow(name: str) -> TokenStore:
        gate.wait(5)
        return real(name)

    monkeypatch.setattr(account_module, "open_store", slow)
    section.backend.set("encrypted-file")
    section.use_backend()
    time.sleep(0.2)
    # The window stays usable meanwhile: the View menu saves the theme
    settings = config.load()
    settings.theme = "light"
    config.save(settings)
    gate.set()
    settle(root, section)

    assert config.load().token_backend == "encrypted-file"
    assert config.load().theme == "light"


def open_find(section: AccountSection, copied: str = "") -> FindForm:
    section.clipboard_clear()
    section.clipboard_append(copied)
    section.open_page(FIND)
    wait(section, lambda: section.form is not None)
    return form_of(section, FindForm)


def labels(widget: tk.Misc) -> str:
    texts = [str(child.cget("text")) for child in widget.winfo_children() if "text" in child.keys()]  # noqa: SIM118
    return "\n".join([*texts, *(labels(child) for child in widget.winfo_children())])


@pytest.fixture
def no_tokens_around(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(find_module.os, "environ", {})


@pytest.mark.usefixtures("no_tokens_around")
def test_a_copied_bot_token_is_stored_once_discord_knows_it(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring, discord: FakeDiscord
):
    secret = bot_token(APP)
    form = open_find(section, secret)

    assert form.status.get() == "Found 1"
    assert f"Bot token of application {APP}" in labels(form.results)
    assert "From the clipboard" in labels(form.results)
    assert secret not in labels(form)
    assert not vault.entries

    form.store_button.invoke()
    wait(root, lambda: not form.winfo_exists() or not form.busy)
    settle(root, section)

    assert discord.calls[0][2]["Authorization"] == f"Bot {secret}"
    assert KeyringStore().get(token_account(WIDGET_APP)).access_token == secret
    assert section.status.get() == f"Stored the bot token of Stats ({WIDGET_APP})"
    assert section.rail.selected == token_account(WIDGET_APP)
    assert section.tokens.found == WIDGET_APP


@pytest.mark.usefixtures("no_tokens_around", "vault")
def test_a_token_copied_later_is_seen_when_the_window_gets_the_focus_back(
    section: AccountSection,
):
    form = open_find(section)
    assert form.status.get() == "Nothing found yet"
    assert form.store_button.instate(["disabled"])

    section.clipboard_clear()
    section.clipboard_append(bot_token(APP))

    for _ in range(2):
        section.winfo_toplevel().event_generate("<FocusIn>")

        # Drops a generated focus event after other tests had a window. It sends a real one
        if section.tk.call("tk", "windowingsystem") == "aqua":
            form.look()

    section.update()

    assert len(form.results.winfo_children()) == 1
    assert form.store_button.instate(["!disabled"])


@pytest.mark.usefixtures("no_tokens_around")
def test_a_token_that_discord_refuses_is_not_stored(
    root: tk.Tk, section: AccountSection, vault: MemoryKeyring, discord: FakeDiscord
):
    discord.routes["GET", f"{API}/oauth2/applications/@me"] = httpx.Response(401, json={})
    form = open_find(section, bot_token(APP))

    form.store_button.invoke()
    wait(root, lambda: not form.busy)
    form.look()

    assert form.winfo_exists()
    assert form.status.get().startswith("the clipboard: ")
    assert "401" in form.status.get()
    assert not vault.entries
    form.cancel()


@pytest.mark.usefixtures("no_tokens_around", "vault")
def test_a_folder_gives_a_bot_token_and_a_client_secret_to_sign_in_with(
    root: tk.Tk, section: AccountSection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    secret = "s3cr3t-_" * 4
    settings = tmp_path / ".env"
    settings.write_text(f"TOKEN={bot_token(APP)}\nCLIENT_SECRET={secret}\n", "utf-8")
    monkeypatch.setattr(filedialog, "askdirectory", lambda **_: str(tmp_path))
    form = open_find(section)

    form.choose_folder()
    wait(root, lambda: not form.busy)

    assert form.status.get() == "Found 2"
    assert labels(form.results).count(f"From {settings}") == 2
    assert secret not in labels(form)

    form.sign_in(next(found for found in form.found.values() if not found.bot))
    wait(root, lambda: not section.busy)
    sign_in = form_of(section, SignInForm)
    assert not form.winfo_exists()
    assert (sign_in.client_id.get(), sign_in.client_secret.get()) == (APP, secret)
    sign_in.cancel()


@pytest.mark.usefixtures("no_tokens_around", "vault")
def test_a_folder_without_credentials_says_so(
    root: tk.Tk, section: AccountSection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(filedialog, "askdirectory", lambda **_: str(tmp_path))
    form = open_find(section)

    form.choose_folder()
    wait(root, lambda: not form.busy)

    assert form.status.get() == f"No bot token or client secret in {tmp_path}"


# The portal copies both without a name, and any 32 letters could be anything
@pytest.mark.usefixtures("no_tokens_around", "vault")
def test_a_bare_client_secret_counts_after_the_id_of_its_application(section: AccountSection):
    secret = "s3cr3t-_" * 4
    form = open_find(section, secret)
    assert not form.found

    for copied in (APP, secret):
        section.clipboard_clear()
        section.clipboard_append(copied)
        form.look()

    assert [(one.application_id, one.bot) for one in form.found.values()] == [(APP, False)]
    # Nothing in it can be stored, a client secret is only for signing in
    assert form.store_button.instate(["disabled"])


@pytest.mark.usefixtures("vault")
def test_the_environment_is_looked_at_and_a_token_left_out_is_not_stored(
    section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(find_module.os, "environ", {"BOT": bot_token(APP)})
    form = open_find(section)
    assert "From the environment" in labels(form.results)

    form.chosen[bot_token(APP)].set(value=False)
    form.look()

    assert form.store_button.instate(["disabled"])


# Without a keyring: a passphrase is only asked for once there is something to store
@pytest.mark.usefixtures("no_tokens_around", "discord")
def test_finding_opens_no_store_and_a_cancelled_passphrase_stores_nothing(
    root: tk.Tk, section: AccountSection, monkeypatch: pytest.MonkeyPatch
):
    asked = MagicMock(return_value=None)
    monkeypatch.setattr(prompt, "ask_secret", asked)
    form = open_find(section, bot_token(APP))
    assert not asked.called

    form.store_button.invoke()
    wait(root, lambda: not form.busy)

    assert asked.called
    assert form.status.get() == "Nothing was stored, the token store did not open"
    assert form.store_button.instate(["!disabled"])
    form.cancel()


@pytest.mark.usefixtures("no_tokens_around", "vault")
def test_the_page_forgets_what_it_found_when_it_closes(section: AccountSection):
    form = open_find(section, bot_token(APP))

    form.cancel()

    assert not form.found
    assert not form.chosen
    assert section.form is None
