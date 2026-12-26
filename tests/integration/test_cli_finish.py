import io
import json
import os
import subprocess
import sys
import threading
import time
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
from discord_profile_studio.core.entry import parse_time
from discord_profile_studio.models import (
    ActivityType,
    Asset,
    Button,
    Favourite,
    FieldType,
    Party,
    StatusDisplay,
    TimestampMode,
    Timestamps,
    Widget,
    WidgetField,
)
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import favourite_from_dict
from discord_profile_studio.widgets.api import token_account
from tests.conftest import WIDGET_APP, FakeDiscord, MemoryStore

runner = CliRunner()


@pytest.fixture(autouse=True)
def repository(store: Path, monkeypatch: pytest.MonkeyPatch) -> FavouriteRepository:
    for module in (favourites_cli, widgets_cli, options):
        monkeypatch.setattr(module, "favourites_file", lambda: store)
    return FavouriteRepository(store)


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    tokens = MemoryStore()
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


def test_an_os_error_without_a_file_is_one_line_without_its_secret(
    monkeypatch: pytest.MonkeyPatch,
):
    def refused() -> bool:
        msg = "the session bus refused token=abcdefghijkl"
        raise OSError(msg)

    monkeypatch.setattr(tray_cli, "_studio_running", refused)

    result = dps("tray", "status")

    assert result.exit_code == 1
    assert result.stderr.strip() == "error the session bus refused token=********ijkl"


@pytest.mark.posix
@pytest.mark.parametrize("command", ["config path", "presence pipe"])
def test_a_reader_that_goes_away_ends_the_command_without_a_word(tmp_path: Path, command: str):
    read_end, write_end = os.pipe()
    os.close(read_end)

    with os.fdopen(write_end, "wb") as gone:
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "discord_profile_studio", *command.split()],
            input=b"{}\n",
            stdout=gone,
            stderr=subprocess.PIPE,
            env={**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)},
            check=False,
        )

    assert (result.returncode, result.stderr) == (1, b"")


def test_a_dps_file_that_cannot_be_read_is_named(repository: FavouriteRepository, tmp_path: Path):
    broken, empty = tmp_path / "broken.json", tmp_path / "empty.json"
    broken.write_text("{broken")
    empty.write_text('{"version": 1, "favourites": []}')

    unreadable = dps("fav", "import", "--source", "dps", str(broken))
    nothing = dps("fav", "import", "--source", "dps", str(empty))

    assert (unreadable.exit_code, nothing.exit_code) == (1, 1)
    assert "broken.json: not valid JSON" in unreadable.stderr
    assert "no favourites found in empty.json" in nothing.stderr
    assert repository.all() == []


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


ALL_OPTIONS = [
    "-c", "123456789012345678", "-d", "Writing", "-s", "Tests",
    "--large-image", "logo", "--small-image", "badge",
    "--name", "Studio", "--type", "listening", "--status-display", "details",
    "--details-url", "https://example.com/d", "--state-url", "https://example.com/s",
    "--large-text", "Big", "--large-url", "https://example.com/l",
    "--small-text", "Small", "--small-url", "https://example.com/m",
    "--party-size", "2", "--party-max", "5",
    "--timestamps", "custom", "--start", "2030-01-01 10:00:00", "--end", "2030-01-01 11:00:00",
    "--button1-label", "a, b; c=d", "--button1-url", "https://example.com/1",
    "--button2-label", "Two", "--button2-url", "https://example.com/2",
]  # fmt: skip


def test_save_sets_every_presence_field(repository: FavouriteRepository):
    result = dps("fav", "save", "Coding", *ALL_OPTIONS)

    assert result.exit_code == 0, result.output
    presence = repository.get("Coding").presence
    assert (presence.name, presence.activity_type, presence.status_display) == (
        "Studio",
        ActivityType.LISTENING,
        StatusDisplay.DETAILS,
    )
    assert (presence.details_url, presence.state_url) == (
        "https://example.com/d",
        "https://example.com/s",
    )
    assert presence.large_image == Asset("logo", "Big", "https://example.com/l")
    assert presence.small_image == Asset("badge", "Small", "https://example.com/m")
    assert presence.party == Party(2, 5)
    assert presence.timestamps.mode is TimestampMode.CUSTOM
    assert presence.timestamps.start == parse_time("2030-01-01 10:00:00")
    assert presence.timestamps.end == parse_time("2030-01-01 11:00:00")
    assert presence.buttons == [
        Button("a, b; c=d", "https://example.com/1"),
        Button("Two", "https://example.com/2"),
    ]


def test_a_favourite_saved_with_every_option_loads_back_equal(repository: FavouriteRepository):
    dps("fav", "save", "Coding", *ALL_OPTIONS)
    shown = json.loads(dps("fav", "show", "Coding").stdout)

    assert favourite_from_dict(shown).presence == repository.get("Coding").presence
    assert shown["presence"]["buttons"][0]["label"] == "a, b; c=d"


def test_save_clears_the_new_fields_with_empty_values(repository: FavouriteRepository):
    dps("fav", "save", "Coding", *ALL_OPTIONS)
    result = dps(
        "fav", "save", "Coding", "--name", "", "--large-text", "", "--small-url", "",
        "--details-url", "", "--party-size", "", "--party-max", "", "--start", "", "--end", "",
        "--timestamps", "none", "--button1-label", "", "--button1-url", "",
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    presence = repository.get("Coding").presence
    assert (presence.name, presence.large_image.text, presence.small_image.url) == ("", "", "")
    assert presence.party == Party()
    assert presence.timestamps == Timestamps()
    assert presence.buttons == [Button("Two", "https://example.com/2")]
    assert presence.activity_type is ActivityType.LISTENING


def test_save_keeps_the_fields_it_is_not_given(repository: FavouriteRepository):
    dps("fav", "save", "Coding", *ALL_OPTIONS)
    dps("fav", "save", "Coding", "--button2-label", "Other")

    presence = repository.get("Coding").presence
    assert presence.buttons[1] == Button("Other", "https://example.com/2")
    assert presence.party == Party(2, 5)
    assert presence.name == "Studio"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--name", "x"], "--name: use at least 2 characters"),
        (["--name", "x" * 129], "--name: use at most 128"),
        (["--type", "dancing"], "--type: expected one of: playing, listening"),
        (["--status-display", "x"], "--status-display: expected one of: name, state"),
        (["--details-url", "ftp://x.io"], "--details-url: expected a link"),
        (["--large-text", "x"], "--large-text: use at least 2"),
        (["--small-url", "nope"], "--small-url: expected a link"),
        (["--party-size", "two"], "--party-size: expected a whole number"),
        (["--party-size", "3"], "--party-size and --party-max: set the maximum too"),
        (["--party-size", "6", "--party-max", "5"], "not above the maximum"),
        (["--timestamps", "soon"], "--timestamps: expected one of"),
        (["--start", "tomorrow"], "--start: expected a time like"),
        (["--timestamps", "custom"], "--timestamps, --start and --end: set a start or an end"),
        (
            ["--timestamps", "custom",
                "--start", "2030-01-01 10:00:00", "--end", "2029-01-01 00:00:00"],
            "set an end later than the start",
        ),
        (["--button1-label", "x" * 33, "--button1-url", "https://x.io"], "--button1-label"),
        (["--button1-label", "Go"], "enter a link"),
        (["--button1-url", "https://x.io"], "enter a label"),
    ],
)  # fmt: skip
def test_save_refuses_a_bad_value_and_stores_nothing(
    repository: FavouriteRepository, options: list[str], message: str
):
    result = dps("fav", "save", "Coding", "-d", "Kept", *options, "-s", "Never")

    assert result.exit_code == 1
    assert message in result.stderr
    assert repository.all() == []


@pytest.mark.parametrize(
    ("options", "messages"),
    [
        (["--button2-url", "ftp://nope"], ["--button2-url: expected a link", "--button2-label"]),
        (["--button2-label", "Go"], ["--button2-url: enter a link"]),
    ],
)
def test_save_checks_a_second_button_without_a_first(
    repository: FavouriteRepository, options: list[str], messages: list[str]
):
    result = dps("fav", "save", "Coding", *options)

    assert result.exit_code == 1
    assert all(message in result.stderr for message in messages)
    assert repository.all() == []


def test_a_second_button_without_a_first_becomes_the_first(repository: FavouriteRepository):
    result = dps("fav", "save", "Coding", "--button2-label", "Go", "--button2-url", "https://x.io")

    assert result.exit_code == 0, result.output
    assert repository.get("Coding").presence.buttons == [Button("Go", "https://x.io")]


def test_save_strips_the_name_and_the_client_id(repository: FavouriteRepository):
    dps("fav", "save", "Coding")
    result = dps("fav", "save", " Coding ", "--client-id", " 123456789012345678 ")

    assert result.exit_code == 0, result.output
    assert [favourite.name for favourite in repository.all()] == ["Coding"]
    assert repository.get("Coding").presence.client_id == "123456789012345678"


def test_save_still_finds_a_favourite_stored_with_spaces(repository: FavouriteRepository):
    repository.add(Favourite(name=" Imported"))

    dps("fav", "save", " Imported", "--name", "Studio")

    assert [favourite.name for favourite in repository.all()] == [" Imported"]
    assert repository.get(" Imported").presence.name == "Studio"


def test_save_warns_about_a_time_that_the_mode_does_not_use():
    start = ("--start", "2030-01-01 10:00:00")
    unused = dps("fav", "save", "Coding", *start)
    custom = dps("fav", "save", "Coding", *start, "--timestamps", "custom")
    kept = dps("fav", "save", "Coding", *start)
    cleared = dps("fav", "save", "Coding", "--start", "", "--timestamps", "none")

    assert [result.exit_code for result in (unused, custom, kept, cleared)] == [0, 0, 0, 0]
    assert "--timestamps custom" in unused.stderr
    assert (custom.stderr, kept.stderr, cleared.stderr) == ("", "", "")


def test_a_bad_value_leaves_the_stored_favourite_as_it_was(repository: FavouriteRepository):
    dps("fav", "save", "Coding", "--name", "Studio")
    result = dps("fav", "save", "Coding", "--name", "Better", "--party-size", "x")

    assert result.exit_code == 1
    assert repository.get("Coding").presence.name == "Studio"


def test_a_stored_value_that_is_off_does_not_block_another_change(
    repository: FavouriteRepository,
):
    dps("fav", "save", "Coding", "--large-text", "Fine")
    favourite = repository.get("Coding")
    favourite.presence.details = "x"
    repository.update(favourite)

    assert dps("fav", "save", "Coding", "--name", "Studio").exit_code == 0


def test_a_stored_text_that_is_off_does_not_block_its_image_key(repository: FavouriteRepository):
    dps("fav", "save", "Coding")
    favourite = repository.get("Coding")
    favourite.presence.large_image.text = "x"
    repository.update(favourite)

    assert dps("fav", "save", "Coding", "--large-image", "foo").exit_code == 0
    assert repository.get("Coding").presence.large_image.key == "foo"
    result = dps("fav", "save", "Coding", "--large-text", "y")
    assert result.exit_code == 1
    assert "--large-text: use at least 2" in result.stderr


def test_a_favourite_with_three_buttons_can_still_change_one(repository: FavouriteRepository):
    dps("fav", "save", "Coding")
    favourite = repository.get("Coding")
    favourite.presence.buttons = [Button(f"B{i}", f"https://example.com/{i}") for i in range(3)]
    repository.update(favourite)

    assert dps("fav", "save", "Coding", "--button1-label", "New").exit_code == 0
    assert [b.label for b in repository.get("Coding").presence.buttons] == ["New", "B1", "B2"]

    result = dps("fav", "save", "Coding", "--button1-label", "x" * 33)
    assert result.exit_code == 1
    assert "--button1-label: use at most 32" in result.stderr
    assert "--button2" not in result.stderr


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


def test_forget_the_bot_token(tokens: MemoryStore):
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
def test_widget_show_json(tokens: MemoryStore):
    del tokens
    shown = json.loads(dps("widget", "show", WIDGET_APP, "--json").stdout)

    assert shown["draft"] is True
    assert shown["fields"] == {"rank": "text", "level": "number", "cover": "image"}


def test_a_blank_bot_token_is_refused(tokens: MemoryStore, discord: FakeDiscord):
    tokens.tokens.clear()

    result = dps("widget", "token", prompt="   \n")

    assert result.exit_code == 1
    assert discord.calls == []


def test_a_secret_prompt_without_input_fails_instead_of_waiting(tokens: MemoryStore):
    tokens.tokens.clear()

    result = dps("widget", "token", prompt="")

    assert result.exit_code == 1
    assert "run this in a terminal or pipe it in" in result.stderr


def test_a_terminal_prompt_goes_to_stderr(monkeypatch: pytest.MonkeyPatch, tokens: MemoryStore):
    tokens.tokens.clear()
    monkeypatch.setattr(console_cli, "interactive", lambda: True)

    result = dps("widget", "token", prompt="\n")

    assert "Bot token" in result.stderr


def test_a_terminal_question_goes_to_stderr_and_takes_the_answer(
    monkeypatch: pytest.MonkeyPatch, repository: FavouriteRepository
):
    monkeypatch.setattr(console_cli, "interactive", lambda: True)
    repository.add(Favourite(name="Coding"))

    kept = dps("fav", "delete", "Coding", prompt="\n")
    assert len(repository.all()) == 1

    removed = dps("fav", "delete", "Coding", prompt="y\n")

    assert repository.all() == []
    assert (kept.exit_code, removed.exit_code) == (0, 0)
    assert "'Coding'" in removed.stderr
    assert "[y/N]" in removed.stderr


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


def test_completion_of_the_import_formats():
    env = {
        "_DPS_COMPLETE": "complete_bash",
        "COMP_WORDS": "dps fav import --source c",
        "COMP_CWORD": "4",
    }

    result = runner.invoke(app, [], env=env, prog_name="dps")

    assert result.stdout.split() == ["customrp"]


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


def test_git_bash_secret_prompt_asks_again_after_an_empty_answer(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(console_cli, "_stty", lambda _: True)
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n\ns3cr3t\n"))

    assert console_cli.ask("Bot token", secret=True) == "s3cr3t"


def test_git_bash_secret_prompt_turns_the_echo_on_again_when_the_input_ends(
    monkeypatch: pytest.MonkeyPatch,
):
    stty_modes: list[str] = []
    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)
    monkeypatch.setattr(console_cli, "_stty", lambda mode: stty_modes.append(mode) or True)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))

    with pytest.raises(console_cli.typer.Abort):
        console_cli.ask("Bot token", secret=True)

    assert stty_modes == ["-echo", "echo"]


@pytest.mark.posix
def test_git_bash_secret_prompt_hides_the_input_of_a_real_terminal(
    monkeypatch: pytest.MonkeyPatch,
):
    import pty  # noqa: PLC0415
    import termios  # noqa: PLC0415

    keyboard, terminal = pty.openpty()

    def echoes() -> bool:
        return bool(termios.tcgetattr(terminal)[3] & termios.ECHO)

    hidden: list[bool] = []

    def type_once_hidden() -> None:
        deadline = time.monotonic() + 5

        while echoes() and time.monotonic() < deadline:
            time.sleep(0.01)

        hidden.append(not echoes())
        os.write(keyboard, b"s3cr3t\n")

    monkeypatch.setattr(console_cli, "_msys_pty", lambda _: True)

    with os.fdopen(terminal, "r") as stdin:
        monkeypatch.setattr(sys, "stdin", stdin)
        assert echoes()
        threading.Thread(target=type_once_hidden, daemon=True).start()

        assert console_cli.ask("Bot token", secret=True) == "s3cr3t"
        assert hidden == [True]
        assert echoes()

    os.close(keyboard)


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

    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert console_cli.confirm("Delete 'Coding'?") is False

    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    assert console_cli.confirm("Delete 'Coding'?") is True
    assert "Delete 'Coding'? [y/N]:" in stderr.getvalue()

    monkeypatch.setattr(sys, "stdin", io.StringIO("maybe\ny\n"))
    assert console_cli.confirm("Delete 'Coding'?") is True
    assert "invalid input" in stderr.getvalue()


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
