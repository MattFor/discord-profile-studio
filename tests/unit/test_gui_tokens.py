import gc
import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from pathlib import Path
from tkinter import messagebox
from unittest.mock import MagicMock

import keyring.core
import pytest
from keyring.backends import fail
from pytest_mock import MockerFixture

from discord_profile_studio.auth import encrypted_store, store as store_module
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AuthError
from discord_profile_studio.gui import tokens as tokens_module
from discord_profile_studio.gui.components import prompt
from discord_profile_studio.gui.tokens import EMPTY, MISMATCH, TokenAccess

pytestmark = pytest.mark.gui

PASSPHRASE = "correct horse battery staple"
SECRET = "aBcDeFgHiJkLmNoPqRsTuVwXyZ012345"


# The store opens on a thread: a collection there must never free a Tk object
@pytest.fixture(autouse=True)
def tk_garbage() -> Iterator[None]:
    gc.collect()
    gc.disable()
    yield
    gc.enable()
    gc.collect()


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(keyring.core, "_keyring_backend", fail.Keyring())
    monkeypatch.setattr(store_module, "token_file", lambda: tmp_path / "tokens.enc")
    monkeypatch.setattr(config, "settings_file", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(encrypted_store, "KDF_ITERATIONS", 1_000)
    return tmp_path / "tokens.enc"


@pytest.fixture
def access(root: tk.Tk) -> TokenAccess:
    return TokenAccess(root)


def answers(mocker: MockerFixture, *given: str | None) -> MagicMock:
    return mocker.patch.object(prompt, "ask_secret", side_effect=list(given))


def prompts(ask: MagicMock) -> list[str]:
    return [call.args[2] for call in ask.call_args_list]


def existing(path: Path) -> None:
    EncryptedFileStore(path, PASSPHRASE).set("main", Token(access_token=SECRET))


def wait(widget: tk.Misc, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5

    while not condition():
        assert time.monotonic() < deadline, "the token store never answered"
        widget.update()
        time.sleep(0.01)


def unlocked(access: TokenAccess) -> TokenStore | None:
    found: list[TokenStore | None] = []
    access.store(found.append)
    wait(access.parent, lambda: bool(found))
    return found[0]


def opened(access: TokenAccess) -> TokenStore | Exception:
    found: list[TokenStore | Exception] = []
    access.opened(found.append)
    wait(access.parent, lambda: bool(found))
    return found[0]


class SlowOpen:
    def __init__(self) -> None:
        self.release: threading.Event = threading.Event()
        self.threads: list[threading.Thread] = []
        self.made: list[TokenStore] = []

    def __call__(self) -> TokenStore:
        self.threads.append(threading.current_thread())
        self.release.wait(5)
        self.made.append(EncryptedFileStore(Path("unused.enc")))
        return self.made[-1]


def test_a_new_store_asks_for_the_passphrase_twice(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, PASSPHRASE, PASSPHRASE)

    store = unlocked(access)

    assert isinstance(store, EncryptedFileStore)
    assert not store.locked
    assert len(prompts(ask)) == 2
    assert "Creating a new encrypted token store" in prompts(ask)[0]


def test_a_mismatched_repeat_asks_again(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, PASSPHRASE, "typo", PASSPHRASE, PASSPHRASE)

    assert unlocked(access) is not None
    assert prompts(ask)[2].startswith(MISMATCH)


def test_an_empty_passphrase_is_refused(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, "", PASSPHRASE, PASSPHRASE)

    assert unlocked(access) is not None
    assert prompts(ask)[1].startswith(EMPTY)


def test_an_existing_store_asks_once(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE)

    store = unlocked(access)

    assert store is not None
    assert store.get("main").access_token == SECRET
    assert len(prompts(ask)) == 1


def test_a_wrong_passphrase_says_so_and_can_be_retried(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, "wrong", PASSPHRASE)

    store = unlocked(access)

    assert store is not None
    assert "wrong passphrase" in prompts(ask)[1]
    assert store.accounts() == ["main"]


def test_the_unlocked_store_is_kept_for_the_window(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE)

    first = unlocked(access)

    assert unlocked(access) is first
    assert ask.call_count == 1


def test_a_cancelled_prompt_returns_none_and_asks_again_next_time(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, None, PASSPHRASE)

    assert unlocked(access) is None
    assert unlocked(access) is not None
    assert ask.call_count == 2


@pytest.mark.parametrize("nested", [False, True])
def test_a_cancelled_prompt_answers_everyone_who_waited_for_it(
    access: TokenAccess, isolated: Path, mocker: MockerFixture, *, nested: bool
):
    existing(isolated)
    ask = answers(mocker, None, PASSPHRASE)
    found: list[TokenStore | None] = []

    access.store(found.append)

    if nested:
        access.opened(lambda _: access.store(found.append))
    else:
        access.store(found.append)

    wait(access.parent, lambda: len(found) == 2)

    assert found == [None, None]
    assert ask.call_count == 1
    assert unlocked(access) is not None


def test_cancelling_the_repeat_returns_none(access: TokenAccess, mocker: MockerFixture):
    answers(mocker, PASSPHRASE, None)

    assert unlocked(access) is None


def test_forget_opens_the_store_again(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE, PASSPHRASE)

    unlocked(access)
    access.forget()
    unlocked(access)

    assert ask.call_count == 2


@pytest.mark.parametrize("damage", [b"not json", b"\xff\xfe\x00"])
def test_a_damaged_store_shows_the_problem_in_the_prompt(
    access: TokenAccess, isolated: Path, mocker: MockerFixture, damage: bytes
):
    isolated.write_bytes(damage)
    ask = answers(mocker, PASSPHRASE, None)

    assert unlocked(access) is None
    assert "Could not read the token store" in prompts(ask)[1]


def test_a_failing_backend_shows_a_message_without_the_secret(
    access: TokenAccess, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    def broken() -> None:
        msg = f"backend exploded, token={SECRET}"
        raise AuthError(msg)

    monkeypatch.setattr(tokens_module, "open_store", broken)
    shown = mocker.patch.object(messagebox, "showerror")

    assert unlocked(access) is None

    message = shown.call_args.args[1]
    assert "backend exploded" in message
    assert SECRET not in message


def test_every_token_store_dialog_is_held_open_by_the_guard(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    guard = MagicMock()
    context = guard.return_value
    seen: list[tuple[int, int]] = []

    def answer(*_: object, **__: object) -> None:
        seen.append((context.__enter__.call_count, context.__exit__.call_count))

    mocker.patch.object(prompt, "ask_secret", side_effect=answer)
    mocker.patch.object(messagebox, "showerror", side_effect=answer)
    access = TokenAccess(root, guard)

    unlocked(access)
    monkeypatch.setattr(tokens_module, "open_store", mocker.Mock(side_effect=AuthError("broken")))
    unlocked(access)

    assert seen == [(1, 0), (2, 1)]
    assert context.__exit__.call_count == 2


def test_opened_never_asks(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker)

    store = opened(access)

    assert isinstance(store, EncryptedFileStore)
    assert store.locked
    assert ask.call_count == 0


def test_the_store_opens_off_the_tk_thread_and_everyone_waits_for_one_open(
    root: tk.Tk, access: TokenAccess, monkeypatch: pytest.MonkeyPatch
):
    slow = SlowOpen()
    monkeypatch.setattr(tokens_module, "open_store", slow)
    found: list[TokenStore | Exception] = []

    access.opened(found.append)
    access.opened(found.append)
    root.update()

    assert found == []
    slow.release.set()
    wait(root, lambda: len(found) == 2)
    assert found == [slow.made[0], slow.made[0]]
    assert opened(access) is slow.made[0]
    assert len(slow.threads) == 1
    assert slow.threads[0] is not threading.main_thread()


def test_an_open_from_before_forget_is_not_kept(
    root: tk.Tk, access: TokenAccess, monkeypatch: pytest.MonkeyPatch
):
    slow = SlowOpen()
    monkeypatch.setattr(tokens_module, "open_store", slow)
    found: list[TokenStore | Exception] = []

    access.opened(found.append)
    access.forget()
    slow.release.set()
    wait(root, lambda: bool(found))

    assert len(slow.made) == 2
    assert found == [slow.made[1]]
    assert opened(access) is slow.made[1]


def test_a_failed_open_answers_every_caller_and_is_tried_again_next_time(
    root: tk.Tk, access: TokenAccess, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    failure = AuthError("The OS keyring is locked")
    failing = mocker.Mock(side_effect=failure)
    monkeypatch.setattr(tokens_module, "open_store", failing)
    shown = mocker.patch.object(messagebox, "showerror")
    found: list[TokenStore | Exception | None] = []

    access.opened(found.append)
    access.store(found.append)
    wait(root, lambda: len(found) == 2)

    assert found == [failure, None]
    assert shown.call_args.args[1] == "The OS keyring is locked"
    assert isinstance(opened(access), AuthError)
    assert failing.call_count == 2


def test_an_unexpected_open_error_shows_only_its_type(
    access: TokenAccess, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    broken = mocker.Mock(side_effect=RuntimeError(f"token={SECRET}"))
    monkeypatch.setattr(tokens_module, "open_store", broken)
    shown = mocker.patch.object(messagebox, "showerror")

    assert unlocked(access) is None
    assert shown.call_args.args[1] == "Unexpected error: RuntimeError"


def test_every_waiter_runs_even_when_an_earlier_one_raises(
    access: TokenAccess, monkeypatch: pytest.MonkeyPatch
):
    reported: list[BaseException] = []

    def report(_kind: object, value: BaseException, _trace: object) -> None:
        reported.append(value)

    monkeypatch.setattr(access.parent, "report_callback_exception", report, raising=False)
    ran: list[str] = []

    def broken(_result: object) -> None:
        msg = "first waiter failed"
        raise RuntimeError(msg)

    access.opened(broken)
    access.opened(lambda _result: ran.append("second"))
    wait(access.parent, lambda: bool(ran))

    assert ran == ["second"]
    wait(access.parent, lambda: bool(reported))
    assert str(reported[0]) == "first waiter failed"
