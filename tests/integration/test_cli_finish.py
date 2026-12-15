import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app, console as console_cli, options
from discord_profile_studio.cli.commands import (
    auth as auth_cli,
    favourites as favourites_cli,
    tray as tray_cli,
    widgets as widgets_cli,
)
from discord_profile_studio.models import Favourite, FieldType, Widget, WidgetField
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.widgets.api import token_account
from tests.conftest import WIDGET_APP, FakeDiscord, MemoryStore

runner = CliRunner()


class Tokens(MemoryStore):
    def delete(self, account: str) -> None:
        self.get(account)
        del self.tokens[account]

    def accounts(self) -> list[str]:
        return sorted(self.tokens)


@pytest.fixture(autouse=True)
def repository(store: Path, monkeypatch: pytest.MonkeyPatch) -> FavouriteRepository:
    for module in (favourites_cli, widgets_cli, options):
        monkeypatch.setattr(module, "favourites_file", lambda: store)
    return FavouriteRepository(store)


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> Tokens:
    tokens = Tokens()
    monkeypatch.setattr(widgets_cli, "unlocked_store", lambda _backend, **_: tokens)  # pyright: ignore[reportUnknownLambdaType]
    return tokens


def dps(*args: str, prompt: str | None = None) -> Result:
    return runner.invoke(app, list(args), input=prompt)


def with_widgets(repository: FavouriteRepository) -> None:
    repository.add(
        Favourite(
            name="Coding",
            widgets=[
                Widget("111", "First", [WidgetField("rank", FieldType.TEXT, "")]),
                Widget(WIDGET_APP, "Stats", [WidgetField("level", FieldType.NUMBER, "7")]),
            ],
        ),
    )


def test_every_command_has_help_text():
    result = dps("--help")

    assert result.exit_code == 0
    for group in ("auth", "config", "fav", "presence", "widget"):
        listing = dps(group, "--help").stdout
        commands = listing.split("Commands:")[1].strip().splitlines()
        assert all(len(entry.split(None, 1)) == 2 for entry in commands), listing
        assert "{" not in listing


def test_version():
    result = dps("--version")

    assert result.exit_code == 0
    assert result.stdout.startswith("dps ")


def test_a_normal_run_logs_nothing_and_verbose_logs_the_command():
    quiet = dps("fav", "list")
    verbose = dps("-v", "fav", "list")

    assert "running command" not in quiet.output
    assert "running command: fav" in verbose.stderr


def test_a_plain_run_prints_no_log_lines(tmp_path: Path):
    env = {
        **os.environ,
        "XDG_CONFIG_HOME": str(tmp_path),
        "XDG_DATA_HOME": str(tmp_path),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
    }
    result = subprocess.run(
        [sys.executable, "-m", "discord_profile_studio", "fav", "list"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert "No favourites saved yet" in result.stdout


def test_errors_go_to_stderr_as_one_line():
    result = dps("fav", "delete", "Nope")

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr.strip() == "error no favourite named 'Nope'"


def test_os_errors_are_one_line_without_a_traceback(tmp_path: Path):
    result = dps("fav", "import", "--source", "dps", str(tmp_path / "missing.json"))

    assert result.exit_code == 1
    assert "No such file or directory" in result.stderr
    assert "Traceback" not in result.output


def test_a_file_that_is_not_text_fails_cleanly(tmp_path: Path):
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\x00\xff\xfe")

    result = dps("fav", "import", "--source", "dps", str(binary))

    assert result.exit_code == 1
    assert result.stderr.startswith("error cannot read")


def test_a_command_not_implemented_yet_fails_cleanly(monkeypatch: pytest.MonkeyPatch):
    def not_ready() -> bool:
        raise NotImplementedError

    monkeypatch.setattr(tray_cli, "_studio_running", not_ready)

    result = dps("tray", "status")

    assert result.exit_code == 1
    assert "not available yet" in result.stderr


def test_save_sets_and_clears_tags(repository: FavouriteRepository):
    dps("fav", "save", "Coding", "--tag", "dev", "-t", " work ", "-t", "dev")

    assert repository.get("Coding").tags == ["dev", "work"]
    dps("fav", "save", "Coding", "-d", "Kept")
    assert repository.get("Coding").tags == ["dev", "work"]
    dps("fav", "save", "Coding", "--tag", "")
    assert repository.get("Coding").tags == []


def test_rename(repository: FavouriteRepository):
    dps("fav", "save", "Coding")

    assert dps("fav", "rename", "Coding", " Docs ").exit_code == 0
    assert [favourite.name for favourite in repository.all()] == ["Docs"]
    assert dps("fav", "rename", "Nope", "Nope").exit_code == 1


def test_duplicate_with_a_free_or_a_given_name(repository: FavouriteRepository):
    dps("fav", "save", "Coding", "-d", "Writing")

    assert "as 'Coding (1)'" in dps("fav", "duplicate", "Coding").stdout
    assert dps("fav", "duplicate", "Coding", "Docs").exit_code == 0
    assert repository.get("Docs").presence.details == "Writing"
    assert dps("fav", "duplicate", "Coding", "Docs").exit_code == 1


def test_list_json_sorted_and_filtered():
    for name in ("b 10", "b 2", "a"):
        dps("fav", "save", name, "-t", "x" if name == "a" else "y")

    everything = json.loads(dps("fav", "list", "--json").stdout)
    tagged = json.loads(dps("fav", "list", "x", "--json").stdout)

    assert [entry["name"] for entry in everything] == ["a", "b 2", "b 10"]
    assert [entry["name"] for entry in tagged] == ["a"]


def test_widget_list_and_move(repository: FavouriteRepository):
    with_widgets(repository)

    assert dps("widget", "move", "Coding", WIDGET_APP, "1").exit_code == 0
    listed = json.loads(dps("widget", "list", "Coding", "--json").stdout)

    assert [entry["application_id"] for entry in listed] == [WIDGET_APP, "111"]
    assert "rank: no value yet" in dps("widget", "list", "Coding").stdout
    assert dps("widget", "move", "Coding", WIDGET_APP, "3").exit_code == 1
    assert dps("widget", "move", "Coding", WIDGET_APP, "0").exit_code == 2


def test_application_ids_must_be_numbers():
    result = dps("widget", "show", "../users/@me")

    assert result.exit_code == 2
    assert "not an application ID" in result.output


def test_add_offline_from_a_sample(repository: FavouriteRepository, tmp_path: Path):
    repository.add(Favourite(name="Coding"))
    sample = tmp_path / "sample.json"
    entries = [{"name": "rank", "type": 1, "value": "Gold"}]
    sample.write_text(json.dumps({"data": {"dynamic": entries}}))

    refused = dps("widget", "add", "Coding", WIDGET_APP, "--offline")
    result = dps("widget", "add", "Coding", WIDGET_APP, "--offline", "--sample", str(sample))

    assert refused.exit_code == 2
    assert result.exit_code == 0, result.output
    assert repository.get("Coding").widgets[0].fields == [
        WidgetField("rank", FieldType.TEXT, "Gold"),
    ]


def test_forget_the_bot_token(tokens: Tokens):
    assert dps("widget", "forget", WIDGET_APP).exit_code == 0
    assert token_account(WIDGET_APP) not in tokens.tokens
    assert "No bot token is stored" in dps("widget", "forget", WIDGET_APP).stdout


def test_push_checks_values_before_the_token_store(
    repository: FavouriteRepository,
    monkeypatch: pytest.MonkeyPatch,
):
    with_widgets(repository)
    monkeypatch.setattr(widgets_cli, "unlocked_store", pytest.fail)

    result = dps("widget", "push", "Coding")

    assert result.exit_code == 1
    assert "First: rank: no value yet" in result.stderr


@pytest.mark.usefixtures("discord")
def test_widget_show_json(tokens: Tokens):
    del tokens
    shown = json.loads(dps("widget", "show", WIDGET_APP, "--json").stdout)

    assert shown["draft"] is True
    assert shown["fields"] == {"rank": "text", "level": "number", "cover": "image"}


def test_a_blank_bot_token_is_refused(tokens: Tokens, discord: FakeDiscord):
    tokens.tokens.clear()

    result = dps("widget", "token", prompt="   \n")

    assert result.exit_code == 1
    assert discord.calls == []


def test_a_secret_prompt_without_input_fails_instead_of_waiting(tokens: Tokens):
    tokens.tokens.clear()

    result = dps("widget", "token", prompt="")

    assert result.exit_code == 1
    assert "run this in a terminal or pipe it in" in result.stderr


def test_a_terminal_prompt_goes_to_stderr(monkeypatch: pytest.MonkeyPatch, tokens: Tokens):
    tokens.tokens.clear()
    monkeypatch.setattr(console_cli, "interactive", lambda: True)

    result = dps("widget", "token", prompt="\n")

    assert "Bot token" in result.stderr


def test_bad_backend_is_a_usage_error_before_any_prompt():
    result = dps("widget", "token", "--backend", "floppy", prompt="secret\n")

    assert result.exit_code == 2
    assert "floppy" in result.output


def test_read_only_commands_do_not_create_the_encrypted_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    path = tmp_path / "tokens.enc"
    monkeypatch.setattr(auth_cli, "open_store", lambda _backend: auth_cli.EncryptedFileStore(path))  # pyright: ignore[reportUnknownLambdaType]
    monkeypatch.setattr(auth_cli, "availability", lambda: {"keyring": False})

    status = dps("auth", "status", "--json")
    listing = dps("auth", "list")

    assert status.exit_code == 0, status.output
    assert json.loads(status.stdout)["accounts"] == []
    assert listing.exit_code == 0
    assert not path.exists()


def test_completion_never_fails(store: Path):
    assert options.complete_favourite("") == []
    store.write_text("{broken")
    assert options.complete_favourite("") == []


def test_completion_of_names_and_widget_ids(repository: FavouriteRepository):
    with_widgets(repository)
    repository.add(Favourite(name="Gaming"))

    env = {
        "_DPS_COMPLETE": "complete_bash",
        "COMP_WORDS": "dps widget set Coding ",
        "COMP_CWORD": "4",
    }
    ids = runner.invoke(app, [], env=env, prog_name="dps")

    assert options.complete_favourite("Co") == ["Coding"]
    assert ids.stdout.split() == ["111", WIDGET_APP]


def test_streams_that_cannot_encode_a_name_do_not_crash(monkeypatch: pytest.MonkeyPatch):
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", stream)

    console_cli.safe_streams()
    stream.write("Coding ✓\n")
    stream.flush()

    assert raw.getvalue() == b"Coding ?\n"


@pytest.mark.parametrize(
    ("pipe_name", "expected"),
    [
        (r"\msys-1888ae32e00d56aa-pty0-from-master", True),
        (r"\cygwin-e022582115c10879-pty1-from-master", True),
        (r"\msys-1888ae32e00d56aa-1234-pipe-0x1", False),
        ("", False),
        (None, False),
    ],
)
def test_msys_pty_name_detection_distinguishes_ptys_from_pipes(
    monkeypatch: pytest.MonkeyPatch,
    pipe_name: str | None,
    expected: bool,  # noqa: FBT001
):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(console_cli, "_pipe_name", lambda _: pipe_name)

    assert console_cli.interactive() is expected


def test_git_bash_secret_prompt_hides_input_with_stty_and_writes_prompt_to_stderr(
    monkeypatch: pytest.MonkeyPatch,
):
    stty_modes: list[str] = []
    stderr = io.StringIO()
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(console_cli, "_stty", lambda mode: stty_modes.append(mode) or True)
    monkeypatch.setattr(sys, "stdin", io.StringIO("s3cr3t\n"))
    monkeypatch.setattr(sys, "stderr", stderr)

    answer = console_cli.ask("Bot token", secret=True)

    assert answer == "s3cr3t"
    assert stty_modes == ["-echo", "echo"]
    assert "Bot token:" in stderr.getvalue()


def test_git_bash_secret_prompt_repeats_when_confirmation_does_not_match(
    monkeypatch: pytest.MonkeyPatch,
):
    stty_modes: list[str] = []
    stderr = io.StringIO()
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(console_cli, "_stty", lambda mode: stty_modes.append(mode) or True)
    monkeypatch.setattr(sys, "stdin", io.StringIO("one\ntwo\nsame\nsame\n"))
    monkeypatch.setattr(sys, "stderr", stderr)

    answer = console_cli.ask("Passphrase", secret=True, confirm=True)

    assert answer == "same"
    assert stty_modes == ["-echo", "echo"] * 4
    assert "do not match" in stderr.getvalue()


def test_git_bash_secret_prompt_refuses_to_echo_when_stty_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(console_cli, "_stty", lambda _: False)

    with pytest.raises(console_cli.typer.Exit):
        console_cli.ask("Bot token", secret=True)


def test_git_bash_confirm_writes_prompt_to_stderr_and_defaults_to_no(
    monkeypatch: pytest.MonkeyPatch,
):
    stderr = io.StringIO()
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(sys, "stderr", stderr)

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    assert console_cli.confirm("Delete 'Coding'?") is False

    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    assert console_cli.confirm("Delete 'Coding'?") is True
    assert "Delete 'Coding'? [y/N]:" in stderr.getvalue()


@pytest.mark.windows
def test_windows_pipe_name_detection_runs_against_real_pipes(monkeypatch: pytest.MonkeyPatch):
    assert sys.platform == "win32"
    import _winapi  # noqa: PLC0415

    pipe_path = rf"\\.\pipe\msys-test-{os.getpid()}-pty0-from-master"
    server = _winapi.CreateNamedPipe(
        pipe_path,
        _winapi.PIPE_ACCESS_DUPLEX,
        _winapi.PIPE_WAIT,
        1,
        4096,
        4096,
        0,
        _winapi.NULL,
    )

    try:
        with Path(pipe_path).open("rb", buffering=0) as client:
            monkeypatch.setattr(sys, "stdin", client)
            assert console_cli.interactive() is True
    finally:
        _winapi.CloseHandle(server)

    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(read_fd, "r") as pipe_in:
            monkeypatch.setattr(sys, "stdin", pipe_in)
            assert console_cli.interactive() is False
    finally:
        os.close(write_fd)
