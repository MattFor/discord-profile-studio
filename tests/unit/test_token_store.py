from __future__ import annotations

import errno
import json
import os
import stat
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, final

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.backends import null
from keyring.errors import KeyringLocked, PasswordDeleteError

from discord_profile_studio.auth import encrypted_store, store as store_module
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.keyring_store import INDEX_KEY, SERVICE, KeyringStore
from discord_profile_studio.auth.store import (
    AUTO,
    ENCRYPTED_FILE,
    KEYRING,
    canonical,
    open_store,
)
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import AuthError, StoreLockedError, TokenNotFoundError

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

ACCESS = "aBcDeFgHiJkLmNoPqRsTuVwXyZ012345"
REFRESH = "0123456789abcdefghijklmnopqrstuv"
PASSPHRASE = "correct horse battery staple"
OTHER_PASSPHRASE = "a different passphrase"


@final
class MemoryKeyring(KeyringBackend):
    priority = 1  # pyright: ignore[reportAssignmentType]

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}
        self.read_error: Exception | None = None
        self.write_error: Exception | None = None
        self.delete_error: Exception | None = None

    def get_password(self, service: str, username: str) -> str | None:
        if self.read_error is not None:
            raise self.read_error

        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        if self.write_error is not None:
            raise self.write_error

        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if self.delete_error is not None:
            raise self.delete_error

        if (service, username) not in self.entries:
            raise PasswordDeleteError(username)

        del self.entries[(service, username)]


def make_token(access: str = ACCESS, refresh: str = REFRESH) -> Token:
    return Token(
        kind=TokenKind.OAUTH,
        access_token=access,
        refresh_token=refresh,
        scopes=["identify", "rpc"],
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(encrypted_store, "KDF_ITERATIONS", 1_000)


@pytest.fixture
def keyring_store() -> Iterator[KeyringStore]:
    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())

    yield KeyringStore()

    keyring.set_keyring(previous)


@pytest.fixture
def token_path(tmp_path: Path) -> Path:
    return tmp_path / "secrets" / "tokens.enc"


@pytest.fixture
def file_store(token_path: Path) -> EncryptedFileStore:
    return EncryptedFileStore(token_path, PASSPHRASE)


def test_keyring_roundtrip(keyring_store: KeyringStore):
    token = make_token()

    keyring_store.set("main", token)

    assert keyring_store.get("main") == token


def test_keyring_reports_itself_available(keyring_store: KeyringStore):
    assert keyring_store.available()


def test_keyring_lists_stored_accounts(keyring_store: KeyringStore):
    keyring_store.set("second", make_token())
    keyring_store.set("first", make_token())

    assert keyring_store.accounts() == ["first", "second"]


def test_keyring_hides_the_index_from_the_account_list(keyring_store: KeyringStore):
    keyring_store.set("main", make_token())

    assert INDEX_KEY not in keyring_store.accounts()


def test_keyring_delete_forgets_the_account(keyring_store: KeyringStore):
    keyring_store.set("main", make_token())
    keyring_store.delete("main")

    assert keyring_store.accounts() == []

    with pytest.raises(TokenNotFoundError):
        keyring_store.get("main")


def test_keyring_get_missing_account_raises(keyring_store: KeyringStore):
    with pytest.raises(TokenNotFoundError):
        keyring_store.get("missing")


def test_keyring_delete_missing_account_raises(keyring_store: KeyringStore):
    with pytest.raises(TokenNotFoundError):
        keyring_store.delete("missing")


@pytest.mark.parametrize("account", [INDEX_KEY, ""])
def test_keyring_rejects_a_reserved_or_empty_account_name(
    keyring_store: KeyringStore, account: str
):
    with pytest.raises(AuthError):
        keyring_store.set(account, make_token())

    assert keyring_store.accounts() == []


@pytest.fixture
def memory(keyring_store: KeyringStore) -> MemoryKeyring:
    assert keyring_store
    backend = keyring.get_keyring()
    assert isinstance(backend, MemoryKeyring)
    return backend


def test_a_disabled_keyring_is_not_available(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(keyring.core, "_keyring_backend", null.Keyring())

    assert not KeyringStore().available()


def test_a_locked_keyring_still_counts_as_available(
    keyring_store: KeyringStore, memory: MemoryKeyring
):
    memory.read_error = KeyringLocked("Failed to unlock the collection!")

    assert keyring_store.available()

    with pytest.raises(AuthError, match="Failed to unlock the collection"):
        keyring_store.accounts()


def test_a_keyring_that_fails_to_answer_is_not_available(
    keyring_store: KeyringStore, memory: MemoryKeyring
):
    memory.read_error = RuntimeError("the bus went away")

    assert not keyring_store.available()


def test_keyring_lists_an_account_once_when_its_token_is_replaced(keyring_store: KeyringStore):
    keyring_store.set("main", make_token())
    keyring_store.set("main", make_token(access="another-access-token"))

    assert keyring_store.accounts() == ["main"]
    assert keyring_store.get("main").access_token == "another-access-token"


@pytest.mark.parametrize("index", ["{broken", '{"main": 1}'])
def test_a_broken_keyring_index_does_not_stop_a_new_sign_in(
    keyring_store: KeyringStore, memory: MemoryKeyring, index: str
):
    memory.entries[(SERVICE, INDEX_KEY)] = index

    assert keyring_store.accounts() == []

    keyring_store.set("main", make_token())

    assert keyring_store.accounts() == ["main"]


def test_a_corrupted_keyring_entry_is_reported_with_its_account(
    keyring_store: KeyringStore, memory: MemoryKeyring
):
    memory.entries[(SERVICE, "main")] = "{broken"

    with pytest.raises(AuthError, match="'main' is corrupted"):
        keyring_store.get("main")


def test_a_backend_error_becomes_an_auth_error_without_the_secret(
    keyring_store: KeyringStore, memory: MemoryKeyring
):
    memory.read_error = RuntimeError(f"the bus went away while sending token={ACCESS}")
    memory.write_error = OSError(f"CredWrite failed, access_token={ACCESS}")

    with pytest.raises(AuthError) as reading:
        keyring_store.get("main")

    with pytest.raises(AuthError) as writing:
        keyring_store.set("main", make_token())

    assert ACCESS not in str(reading.value)
    assert ACCESS not in str(writing.value)
    assert str(writing.value).startswith("Could not write to the keyring")


def test_deleting_a_token_removed_outside_the_app_clears_the_index(
    keyring_store: KeyringStore, memory: MemoryKeyring
):
    keyring_store.set("main", make_token())
    del memory.entries[(SERVICE, "main")]

    with pytest.raises(TokenNotFoundError):
        keyring_store.delete("main")

    assert keyring_store.accounts() == []


@pytest.mark.parametrize(
    "refusal",
    [
        PasswordDeleteError("Can't delete password in keychain: denied"),
        RuntimeError("the bus went away"),
    ],
)
def test_a_refused_delete_keeps_the_token_listed(
    keyring_store: KeyringStore, memory: MemoryKeyring, refusal: Exception
):
    keyring_store.set("main", make_token())
    memory.delete_error = refusal

    with pytest.raises(AuthError, match="Could not remove the keyring entry") as caught:
        keyring_store.delete("main")

    assert not isinstance(caught.value, TokenNotFoundError)
    assert keyring_store.accounts() == ["main"]


@pytest.mark.posix
def test_encrypted_file_permissions(file_store: EncryptedFileStore, token_path: Path):
    file_store.set("main", make_token())

    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(token_path.parent.stat().st_mode) == 0o700


@pytest.mark.posix
def test_encrypted_file_permissions_survive_a_rewrite(
    file_store: EncryptedFileStore, token_path: Path
):
    file_store.set("main", make_token())
    token_path.chmod(0o666)
    file_store.set("other", make_token())

    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600


def test_encrypted_file_never_holds_the_plain_secret(
    file_store: EncryptedFileStore, token_path: Path
):
    file_store.set("main", make_token())

    contents = token_path.read_bytes()

    assert ACCESS.encode() not in contents
    assert REFRESH.encode() not in contents


def test_encrypted_roundtrip(file_store: EncryptedFileStore):
    token = make_token()

    file_store.set("main", token)

    assert file_store.get("main") == token


def test_encrypted_store_survives_a_reopen(file_store: EncryptedFileStore, token_path: Path):
    token = make_token()
    file_store.set("main", token)

    reopened = EncryptedFileStore(token_path)
    reopened.unlock(PASSPHRASE)

    assert reopened.get("main") == token


def test_encrypted_store_keeps_several_accounts(file_store: EncryptedFileStore):
    file_store.set("second", make_token())
    file_store.set("first", make_token(access="another-access-token"))

    assert file_store.accounts() == ["first", "second"]
    assert file_store.get("first").access_token == "another-access-token"


def test_encrypted_delete_removes_the_account(file_store: EncryptedFileStore):
    file_store.set("main", make_token())
    file_store.delete("main")

    assert file_store.accounts() == []


def test_encrypted_delete_missing_account_raises(file_store: EncryptedFileStore):
    file_store.set("main", make_token())

    with pytest.raises(TokenNotFoundError):
        file_store.delete("missing")


def test_encrypted_store_rejects_a_wrong_passphrase(
    file_store: EncryptedFileStore, token_path: Path
):
    file_store.set("main", make_token())

    with pytest.raises(AuthError):
        EncryptedFileStore(token_path, OTHER_PASSPHRASE).accounts()


def test_encrypted_store_rejects_a_corrupted_file(file_store: EncryptedFileStore, token_path: Path):
    file_store.set("main", make_token())
    token_path.write_text("not json at all", encoding="utf-8")

    with pytest.raises(AuthError):
        file_store.accounts()


def test_encrypted_store_rejects_a_binary_file(file_store: EncryptedFileStore, token_path: Path):
    token_path.parent.mkdir(parents=True)
    token_path.write_bytes(b"\xff\xfe\x00garbage")

    with pytest.raises(AuthError, match="Could not read the token store"):
        file_store.accounts()


@pytest.mark.parametrize("iterations", ["1e3", "1e999", '"1000"', "true", "null"])
def test_encrypted_store_rejects_an_iteration_count_that_is_no_integer(
    file_store: EncryptedFileStore, token_path: Path, iterations: str
):
    file_store.set("main", make_token())
    written = token_path.read_text(encoding="utf-8")
    token_path.write_text(
        written.replace('"iterations": 1000', f'"iterations": {iterations}'), encoding="utf-8"
    )

    with pytest.raises(AuthError, match="malformed"):
        EncryptedFileStore(token_path, PASSPHRASE).accounts()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"version": 2}, "Unsupported token store version 2"),
        ({"kdf": "argon2id"}, "Unsupported key derivation 'argon2id'"),
        ({"salt": "not base64!"}, "malformed"),
    ],
)
def test_encrypted_store_never_overwrites_a_file_it_cannot_read(
    file_store: EncryptedFileStore, token_path: Path, change: dict[str, object], message: str
):
    file_store.set("main", make_token())
    written = json.dumps(json.loads(token_path.read_text(encoding="utf-8")) | change)
    token_path.write_text(written, encoding="utf-8")

    with pytest.raises(AuthError, match=message):
        EncryptedFileStore(token_path, PASSPHRASE).set("other", make_token())

    assert token_path.read_text(encoding="utf-8") == written


def test_encrypted_store_rejects_a_file_that_holds_no_record(
    file_store: EncryptedFileStore, token_path: Path
):
    token_path.parent.mkdir(parents=True)
    token_path.write_text("[]", encoding="utf-8")

    with pytest.raises(AuthError, match="malformed"):
        file_store.accounts()


def test_encrypted_store_rejects_an_empty_account_name(file_store: EncryptedFileStore):
    with pytest.raises(AuthError, match="account name is required"):
        file_store.set("", make_token())

    assert not file_store.initialized


def test_encrypted_store_get_missing_account_raises(file_store: EncryptedFileStore):
    with pytest.raises(TokenNotFoundError, match="'missing'"):
        file_store.get("missing")


def test_encrypted_store_is_not_available_where_its_folder_cannot_exist(token_path: Path):
    assert EncryptedFileStore(token_path).available()

    token_path.parent.rmdir()
    token_path.parent.write_text("a file in the way", encoding="utf-8")

    assert not EncryptedFileStore(token_path).available()


def test_a_full_disk_keeps_the_tokens_written_before(
    file_store: EncryptedFileStore, monkeypatch: pytest.MonkeyPatch
):
    def full(_: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    file_store.set("main", make_token())
    monkeypatch.setattr(os, "fsync", full)

    with pytest.raises(AuthError, match=r"Could not write the token store .*No space left"):
        file_store.set("other", make_token())

    assert file_store.accounts() == ["main"]


def test_locked_store_raises(token_path: Path):
    locked = EncryptedFileStore(token_path)

    assert locked.locked

    with pytest.raises(StoreLockedError):
        locked.accounts()

    with pytest.raises(StoreLockedError):
        locked.set("main", make_token())

    with pytest.raises(StoreLockedError):
        locked.get("main")


def test_locking_forgets_the_passphrase(file_store: EncryptedFileStore):
    file_store.set("main", make_token())
    file_store.lock()

    with pytest.raises(StoreLockedError):
        file_store.accounts()

    file_store.unlock(PASSPHRASE)

    assert file_store.accounts() == ["main"]


def test_a_store_unlocked_early_reads_a_file_written_by_another_process(token_path: Path):
    window = EncryptedFileStore(token_path)
    window.unlock(PASSPHRASE)
    EncryptedFileStore(token_path, PASSPHRASE).set("main", make_token())

    assert window.accounts() == ["main"]

    window.set("other", make_token())

    reopened = EncryptedFileStore(token_path)
    reopened.unlock(PASSPHRASE)
    assert reopened.accounts() == ["main", "other"]


def test_a_store_unlocked_early_never_overwrites_a_file_with_another_passphrase(
    token_path: Path,
):
    window = EncryptedFileStore(token_path)
    window.unlock(PASSPHRASE)
    EncryptedFileStore(token_path, OTHER_PASSPHRASE).set("main", make_token())

    with pytest.raises(AuthError):
        window.set("other", make_token())

    assert EncryptedFileStore(token_path, OTHER_PASSPHRASE).accounts() == ["main"]


def test_store_is_uninitialized_until_it_is_written(file_store: EncryptedFileStore):
    assert not file_store.initialized

    file_store.set("main", make_token())

    assert file_store.initialized


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("keyring", KEYRING),
        ("KEYRING", KEYRING),
        ("encrypted-file", ENCRYPTED_FILE),
        ("encrypted_file", ENCRYPTED_FILE),
        ("file", ENCRYPTED_FILE),
        ("  Encrypted  ", ENCRYPTED_FILE),
        ("default", AUTO),
    ],
)
def test_canonical_resolves_backend_names(given: str, expected: str):
    assert canonical(given) == expected


@pytest.mark.parametrize("given", ["", "vault", "gnome-keyring", "1password"])
def test_canonical_rejects_unknown_backends(given: str):
    with pytest.raises(AuthError):
        canonical(given)


def test_open_store_honours_an_explicit_file_backend(
    monkeypatch: pytest.MonkeyPatch, token_path: Path
):
    monkeypatch.setattr(store_module, "token_file", lambda: token_path)

    assert open_store(ENCRYPTED_FILE).name == ENCRYPTED_FILE


def test_open_store_passes_the_passphrase_through(
    monkeypatch: pytest.MonkeyPatch, token_path: Path
):
    monkeypatch.setattr(store_module, "token_file", lambda: token_path)

    store = open_store(ENCRYPTED_FILE, passphrase=PASSPHRASE)

    assert isinstance(store, EncryptedFileStore)
    assert not store.locked


@pytest.mark.usefixtures("keyring_store")
def test_open_store_prefers_the_keyring_when_it_works(
    monkeypatch: pytest.MonkeyPatch, token_path: Path
):
    monkeypatch.setattr(store_module, "token_file", lambda: token_path)
    monkeypatch.setattr(store_module.config, "load", Settings)

    assert open_store().name == KEYRING


def test_open_store_falls_back_when_the_keyring_is_missing(
    monkeypatch: pytest.MonkeyPatch, token_path: Path
):
    monkeypatch.setattr(store_module, "token_file", lambda: token_path)
    monkeypatch.setattr(store_module.config, "load", Settings)
    monkeypatch.setattr(KeyringStore, "available", lambda _: False)

    assert open_store().name == ENCRYPTED_FILE


@pytest.mark.parametrize("settings", ["{broken", '{"token_backend": "vault"}'])
@pytest.mark.parametrize(("works", "expected"), [(True, KEYRING), (False, ENCRYPTED_FILE)])
def test_open_store_picks_a_backend_when_the_settings_name_none(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    settings: str,
    works: bool,  # noqa: FBT001
    expected: str,
):
    path = tmp_path / "settings.json"
    path.write_text(settings, encoding="utf-8")
    monkeypatch.setattr(store_module.config, "settings_file", lambda: path)
    monkeypatch.setattr(store_module, "token_file", lambda: tmp_path / "tokens.enc")
    monkeypatch.setattr(KeyringStore, "available", lambda _: works)

    assert open_store().name == expected


def test_open_store_refuses_an_unavailable_keyring_when_asked_for_it(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(KeyringStore, "available", lambda _: False)

    with pytest.raises(AuthError):
        open_store(KEYRING)
