import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import keyring
import pytest
import typer
from keyring.backends import fail
from typer.testing import CliRunner, Result

from discord_profile_studio.auth import encrypted_store, oauth, store as store_module
from discord_profile_studio.auth.encrypted_store import EncryptedFileStore
from discord_profile_studio.auth.keyring_store import INDEX_KEY, SERVICE, KeyringStore
from discord_profile_studio.auth.oauth import REVOKE_URL, TOKEN_URL
from discord_profile_studio.auth.token import Token
from discord_profile_studio.cli import app, console as console_cli
from discord_profile_studio.cli.commands import auth as auth_cli
from discord_profile_studio.core import config
from discord_profile_studio.widgets.api import API
from tests.conftest import WIDGET_APP, FakeDiscord
from tests.unit.test_find import APP, bot_token
from tests.unit.test_oauth import ACCESS, CLIENT_ID, CLIENT_SECRET, CODE, Recorder, query_of
from tests.unit.test_token_store import OTHER_PASSPHRASE, PASSPHRASE, MemoryKeyring

STATE = "xyz"
REDIRECT = f"http://127.0.0.1:6420/callback?code={CODE}&state={STATE}"

runner = CliRunner()


@pytest.fixture(autouse=True)
def token_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "tokens.enc"

    for module in (store_module, auth_cli):
        monkeypatch.setattr(module, "token_file", lambda: path)

    monkeypatch.setattr(config, "settings_file", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(keyring.core, "_keyring_backend", fail.Keyring())
    monkeypatch.setattr(encrypted_store, "KDF_ITERATIONS", 1_000)
    monkeypatch.setattr(auth_cli, "new_state", lambda: STATE)
    return path


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> MemoryKeyring:
    memory = MemoryKeyring()
    monkeypatch.setattr(keyring.core, "_keyring_backend", memory)
    return memory


@pytest.fixture
def post(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(oauth.httpx, "post", recorder)
    return recorder


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    pages: list[str] = []
    monkeypatch.setattr(typer, "launch", pages.append)
    return pages


@pytest.fixture
def stored(token_path: Path) -> EncryptedFileStore:
    store = EncryptedFileStore(token_path, PASSPHRASE)
    store.set("main", Token(access_token=ACCESS, scopes=["identify"]))
    return store


def dps(*args: str, answers: tuple[str, ...] = ()) -> Result:
    return runner.invoke(app, ["auth", *args], input="".join(f"{answer}\n" for answer in answers))


def login(*args: str, answers: tuple[str, ...]) -> Result:
    return dps("login", "main", "--client-id", CLIENT_ID, *args, answers=answers)


def test_login_stores_the_token_in_a_new_encrypted_store(
    token_path: Path, post: Recorder, opened: list[str]
):
    result = login(answers=(CLIENT_SECRET, PASSPHRASE, REDIRECT))

    assert result.exit_code == 0, result.output
    assert "Stored a token for 'main' in the encrypted-file backend" in result.stdout
    assert f"Creating a new encrypted token store at {token_path}" in result.stderr
    assert EncryptedFileStore(token_path, PASSPHRASE).get("main").access_token == ACCESS
    assert post.calls[0][0] == TOKEN_URL
    assert (post.data["code"], post.data["client_secret"]) == (CODE, CLIENT_SECRET)
    assert query_of(opened[0])["state"] == [STATE]
    assert not any(secret in result.output for secret in (ACCESS, CLIENT_SECRET, PASSPHRASE, CODE))


@pytest.mark.usefixtures("opened", "post")
def test_login_in_a_terminal_asks_for_a_new_passphrase_until_both_match(
    token_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(console_cli, "interactive", lambda: True)

    result = login(answers=(CLIENT_SECRET, "typo", PASSPHRASE, PASSPHRASE, PASSPHRASE, REDIRECT))

    assert result.exit_code == 0, result.output
    assert "do not match" in result.stderr
    assert EncryptedFileStore(token_path, PASSPHRASE).accounts() == ["main"]


def test_login_without_a_browser_asks_for_the_given_scopes_and_redirect(
    vault: MemoryKeyring, post: Recorder, opened: list[str]
):
    redirect = "http://localhost:9000/done"

    result = login(
        "--no-browser", "--client-secret", CLIENT_SECRET, "--redirect-uri", redirect,
        "--scope", "identify", "--scope", "email",
        answers=(CODE,),
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    assert opened == []
    shown = next(line for line in result.stderr.splitlines() if line.startswith("https://"))
    assert query_of(shown)["scope"] == ["identify email"]
    assert query_of(shown)["redirect_uri"] == [post.data["redirect_uri"]] == [redirect]
    assert (SERVICE, "main") in vault.entries


@pytest.mark.usefixtures("opened")
def test_login_refuses_the_answer_of_another_sign_in(token_path: Path, post: Recorder):
    foreign = REDIRECT.replace(STATE, "forged")

    result = login(answers=(CLIENT_SECRET, PASSPHRASE, foreign))

    assert result.exit_code == 1
    assert "carries a different state" in result.stderr
    assert post.calls == []
    assert not token_path.exists()


@pytest.mark.usefixtures("opened")
def test_a_login_that_discord_rejects_keeps_the_stored_token(
    stored: EncryptedFileStore, post: Recorder
):
    post.status, post.payload = 400, {"error": "invalid_grant"}

    result = login(answers=(CLIENT_SECRET, PASSPHRASE, REDIRECT))

    assert result.exit_code == 1
    assert "invalid_grant" in result.stderr
    assert stored.get("main").access_token == ACCESS


def test_a_wrong_passphrase_removes_nothing(stored: EncryptedFileStore):
    result = dps("logout", "main", answers=(OTHER_PASSPHRASE,))

    assert result.exit_code == 1
    assert "wrong passphrase" in result.stderr
    assert OTHER_PASSPHRASE not in result.output
    assert stored.accounts() == ["main"]


def test_logout_removes_only_that_account(stored: EncryptedFileStore, post: Recorder):
    stored.set("other", Token(access_token="kept"))

    result = dps("logout", "main", answers=(PASSPHRASE,))
    again = dps("logout", "main", answers=(PASSPHRASE,))

    assert result.exit_code == 0, result.output
    assert "Removed the token for 'main' from the encrypted-file backend" in result.stdout
    assert stored.accounts() == ["other"]
    assert post.calls == []
    assert again.exit_code == 1
    assert "No token is stored for account 'main'" in again.stderr


def test_logout_before_the_first_login_asks_for_no_passphrase(token_path: Path):
    result = dps("logout", "main")

    assert result.exit_code == 1
    assert "No token is stored for account 'main'" in result.stderr
    assert not token_path.exists()


def test_logout_can_revoke_the_token_on_discord(stored: EncryptedFileStore, post: Recorder):
    result = dps("logout", "main", "--revoke", answers=(PASSPHRASE, CLIENT_ID, CLIENT_SECRET))

    assert result.exit_code == 0, result.output
    assert post.calls[0][0] == REVOKE_URL
    assert (post.data["token"], post.data["client_id"]) == (ACCESS, CLIENT_ID)
    assert stored.accounts() == []


def test_a_token_that_discord_did_not_revoke_stays_stored(
    stored: EncryptedFileStore, monkeypatch: pytest.MonkeyPatch
):
    def offline(*_: object, **__: object) -> httpx.Response:
        msg = "no route to host"
        raise httpx.ConnectError(msg)

    monkeypatch.setattr(oauth.httpx, "post", offline)
    options = ("--revoke", "--client-id", CLIENT_ID, "--client-secret", CLIENT_SECRET)

    result = dps("logout", "main", *options, answers=(PASSPHRASE,))

    assert result.exit_code == 1
    assert "Could not reach Discord" in result.stderr
    assert stored.accounts() == ["main"]


def test_status_shows_masked_tokens_and_their_expiry(stored: EncryptedFileStore):
    past = datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC)
    stored.set("[old]", Token(access_token=ACCESS, expires_at=past))

    result = dps("status", answers=(PASSPHRASE,))

    assert result.exit_code == 0, result.output
    assert "2020-01-02T03:04:05+00:00" in result.stdout
    assert "(expired)" in result.stdout
    assert "never" in result.stdout
    assert "[old]" in result.stdout
    assert ACCESS[-4:] in result.stdout
    assert ACCESS not in result.output


def test_status_json_lists_the_backends_and_the_accounts(stored: EncryptedFileStore):
    future = datetime(2100, 1, 1, tzinfo=UTC)
    stored.set("next", Token(access_token=ACCESS, expires_at=future))

    result = dps("status", "--json", answers=(PASSPHRASE,))

    assert result.exit_code == 0, result.output
    shown = json.loads(result.stdout)
    assert shown["backends"] == {"keyring": False, "encrypted-file": True}
    assert shown["backend"] == "encrypted-file"
    assert [(entry["account"], entry["expires_at"]) for entry in shown["accounts"]] == [
        ("main", None),
        ("next", future.isoformat()),
    ]
    assert shown["accounts"][0]["scopes"] == ["identify"]
    assert not any(entry["expired"] for entry in shown["accounts"])
    assert ACCESS not in result.output


def test_status_without_accounts_says_so():
    result = dps("status")

    assert result.exit_code == 0, result.output
    assert "No accounts are stored in the encrypted-file backend" in result.stdout


def test_status_leaves_out_an_account_whose_keyring_entry_is_gone(vault: MemoryKeyring):
    store = KeyringStore()
    store.set("main", Token(access_token=ACCESS))
    vault.entries[(SERVICE, INDEX_KEY)] = json.dumps(["gone", "main"])

    result = dps("status", "--json")

    assert result.exit_code == 0, result.output
    assert [entry["account"] for entry in json.loads(result.stdout)["accounts"]] == ["main"]


def test_list_prints_one_account_per_line(stored: EncryptedFileStore):
    stored.set("[b]", Token(access_token=ACCESS))

    plain = dps("list", answers=(PASSPHRASE,))
    as_json = dps("list", "--json", answers=(PASSPHRASE,))

    assert plain.stdout.splitlines() == ["[b]", "main"]
    assert json.loads(as_json.stdout) == ["[b]", "main"]


def selected() -> list[str]:
    rows = [row.split("│") for row in dps("store").stdout.splitlines() if "│" in row]
    return [cells[1].strip() for cells in rows if cells[3].strip() == "yes"]


@pytest.mark.usefixtures("token_path", "vault")
def test_store_shows_the_automatic_choice_as_selected():
    before = selected()

    result = dps("store", "auto")

    assert result.exit_code == 0, result.output
    assert (before, selected()) == (["keyring"], ["auto"])


def test_store_chooses_the_backend_for_every_later_command(token_path: Path, vault: MemoryKeyring):
    before = selected()
    result = dps("store", "file")

    assert result.exit_code == 0, result.output
    assert "The token backend is now encrypted-file" in result.stdout
    assert (before, selected()) == (["keyring"], ["encrypted-file"])
    assert "No accounts are stored in the encrypted-file backend" in dps("status").stdout
    assert str(token_path) in dps("store").stdout
    assert vault.entries == {}


def test_store_refuses_a_keyring_that_does_not_work():
    dps("store", "encrypted-file")

    result = dps("store", "keyring")

    assert result.exit_code == 1
    assert "The OS keyring is not available here" in result.stderr
    assert selected() == ["encrypted-file"]


@pytest.fixture
def bot_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "bot"
    folder.mkdir()
    text = f"TOKEN={bot_token(APP)}\nCLIENT_SECRET={'s3cr3t-_' * 4}\n"
    (folder / ".env").write_text(text, "utf-8")
    return folder


@pytest.mark.usefixtures("discord")
@pytest.mark.parametrize(("args", "answers"), [((), ("y",)), (("--yes",), ())])
def test_find_stores_a_bot_token_and_never_shows_it(
    bot_folder: Path, vault: MemoryKeyring, args: tuple[str, ...], answers: tuple[str, ...]
):
    result = dps("find", str(bot_folder), *args, answers=answers)

    assert result.exit_code == 0
    assert f"Stored the bot token for Stats ({WIDGET_APP}) in keyring" in result.output
    assert f"has the client secret of application {APP}" in result.output
    assert bot_token(APP) not in result.output
    assert "s3cr3t" not in result.output
    assert vault.entries
    assert KeyringStore().get(f"widget:{WIDGET_APP}").access_token == bot_token(APP)


@pytest.mark.usefixtures("discord")
def test_find_stores_nothing_without_a_yes(bot_folder: Path, vault: MemoryKeyring):
    result = dps("find", str(bot_folder), answers=("n",))

    assert result.exit_code == 0
    assert not vault.entries


def test_find_leaves_out_a_token_that_discord_refuses(
    bot_folder: Path, vault: MemoryKeyring, discord: FakeDiscord
):
    discord.routes["GET", f"{API}/oauth2/applications/@me"] = httpx.Response(401, json={})

    result = dps("find", str(bot_folder), "--yes")

    assert result.exit_code == 0
    assert "warning" in result.output
    assert not vault.entries


def test_find_says_when_a_folder_has_nothing(tmp_path: Path):
    assert "No bot token or client secret in" in dps("find", str(tmp_path)).output
