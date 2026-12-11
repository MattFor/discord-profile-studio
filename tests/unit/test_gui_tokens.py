import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog
from unittest.mock import MagicMock

import keyring.core
import pytest
from keyring.backends import fail
from pytest_mock import MockerFixture

from discord_profile_studio.auth import encrypted_store, store as store_module
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.token import Token
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import AuthError
from discord_profile_studio.gui import tokens as tokens_module
from discord_profile_studio.gui.tokens import EMPTY, MISMATCH, TokenAccess

pytestmark = pytest.mark.gui

PASSPHRASE = "correct horse battery staple"
SECRET = "aBcDeFgHiJkLmNoPqRsTuVwXyZ012345"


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
    return mocker.patch.object(simpledialog, "askstring", side_effect=list(given))


def prompts(ask: MagicMock) -> list[str]:
    return [call.args[1] for call in ask.call_args_list]


def existing(path: Path) -> None:
    EncryptedFileStore(path, PASSPHRASE).set("main", Token(access_token=SECRET))


def test_a_new_store_asks_for_the_passphrase_twice(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, PASSPHRASE, PASSPHRASE)

    store = access.store()

    assert isinstance(store, EncryptedFileStore)
    assert not store.locked
    assert len(prompts(ask)) == 2
    assert "Creating a new encrypted token store" in prompts(ask)[0]


def test_a_mismatched_repeat_asks_again(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, PASSPHRASE, "typo", PASSPHRASE, PASSPHRASE)

    assert access.store() is not None
    assert prompts(ask)[2].startswith(MISMATCH)


def test_an_empty_passphrase_is_refused(access: TokenAccess, mocker: MockerFixture):
    ask = answers(mocker, "", PASSPHRASE, PASSPHRASE)

    assert access.store() is not None
    assert prompts(ask)[1].startswith(EMPTY)


def test_an_existing_store_asks_once(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE)

    store = access.store()

    assert store is not None
    assert store.get("main").access_token == SECRET
    assert len(prompts(ask)) == 1


def test_a_wrong_passphrase_says_so_and_can_be_retried(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, "wrong", PASSPHRASE)

    store = access.store()

    assert store is not None
    assert "wrong passphrase" in prompts(ask)[1]
    assert store.accounts() == ["main"]


def test_the_unlocked_store_is_kept_for_the_window(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE)

    first = access.store()

    assert access.store() is first
    assert ask.call_count == 1


def test_a_cancelled_prompt_returns_none_and_asks_again_next_time(
    access: TokenAccess, isolated: Path, mocker: MockerFixture
):
    existing(isolated)
    ask = answers(mocker, None, PASSPHRASE)

    assert access.store() is None
    assert access.store() is not None
    assert ask.call_count == 2


def test_cancelling_the_repeat_returns_none(access: TokenAccess, mocker: MockerFixture):
    answers(mocker, PASSPHRASE, None)

    assert access.store() is None


def test_forget_opens_the_store_again(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker, PASSPHRASE, PASSPHRASE)

    access.store()
    access.forget()
    access.store()

    assert ask.call_count == 2


@pytest.mark.parametrize("damage", [b"not json", b"\xff\xfe\x00"])
def test_a_damaged_store_shows_the_problem_in_the_prompt(
    access: TokenAccess, isolated: Path, mocker: MockerFixture, damage: bytes
):
    isolated.write_bytes(damage)
    ask = answers(mocker, PASSPHRASE, None)

    assert access.store() is None
    assert "Could not read the token store" in prompts(ask)[1]


def test_a_failing_backend_shows_a_message_without_the_secret(
    access: TokenAccess, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    def broken() -> None:
        msg = f"backend exploded, token={SECRET}"
        raise AuthError(msg)

    monkeypatch.setattr(tokens_module, "open_store", broken)
    shown = mocker.patch.object(messagebox, "showerror")

    assert access.store() is None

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

    mocker.patch.object(simpledialog, "askstring", side_effect=answer)
    mocker.patch.object(messagebox, "showerror", side_effect=answer)
    access = TokenAccess(root, guard)

    access.store()
    monkeypatch.setattr(tokens_module, "open_store", mocker.Mock(side_effect=AuthError("broken")))
    access.store()

    assert seen == [(1, 0), (2, 1)]
    assert context.__exit__.call_count == 2


def test_opened_never_asks(access: TokenAccess, isolated: Path, mocker: MockerFixture):
    existing(isolated)
    ask = answers(mocker)

    store = access.opened()

    assert isinstance(store, EncryptedFileStore)
    assert store.locked
    assert ask.call_count == 0
