import os
from base64 import urlsafe_b64encode
from pathlib import Path

import pytest

from discord_profile_studio.auth.find import MAX_SIZE, Found, credentials, search

APP = "123456789012345678"
OTHER_APP = "1234567890123456789"
SECRET = "aB3-" * 8


# Built here, so no file of the repository holds something that looks like a token
def bot_token(application_id: str = APP, tail: str = "x") -> str:
    first = urlsafe_b64encode(application_id.encode()).decode().rstrip("=")
    return f"{first}.AbC-_1.{tail * 38}"


def test_the_usual_names_in_a_settings_file_are_found():
    text = f"DISCORD_TOKEN={bot_token()}\nCLIENT_ID={OTHER_APP}\nCLIENT_SECRET='{SECRET}'\n"

    assert credentials(text, ".env") == [
        Found(".env", APP, bot=True, value=bot_token()),
        Found(".env", OTHER_APP, bot=False, value=SECRET),
    ]


@pytest.mark.parametrize(
    "text",
    [
        '{{"clientId": "{app}", "clientSecret": "{secret}"}}',
        "application_id = {app}\nclient-secret: {secret}",
        'client = OAuth(client_id="{app}", client_secret="{secret}")',
    ],
)
def test_a_client_secret_gets_the_id_beside_it(text: str):
    found = credentials(text.format(app=APP, secret=SECRET), "file")

    assert found == [Found("file", APP, bot=False, value=SECRET)]


def test_a_client_secret_without_an_id_takes_the_one_of_the_bot():
    found = credentials(f"token={bot_token()} client_secret={SECRET}", "file")

    assert [one.application_id for one in found] == [APP, APP]
    assert credentials(f"client_secret={SECRET}", "file")[0].application_id == ""


@pytest.mark.parametrize(
    "text",
    [
        "",
        # The shape of a token, but its first part is no ID
        "abcdefghijklmnopqrstuvwx.AbCdEf." + "x" * 38,
        "é" * 24 + ".AbCdEf." + "x" * 38,
        f"{bot_token()[:40]}",
        f"client_secret={SECRET}longer",
        "client_secret=${CLIENT_SECRET}",
    ],
)
def test_what_only_looks_alike_is_left_out(text: str):
    assert credentials(text, "file") == []


def test_a_found_credential_never_prints_itself():
    assert bot_token() not in repr(credentials(bot_token(), "file"))


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")
    return path


def test_a_folder_is_searched_with_the_folders_in_it(tmp_path: Path):
    first = write(tmp_path / "bot" / ".env.local", bot_token())
    write(tmp_path / "bot" / "copy.json", bot_token())
    second = write(tmp_path / "other" / "deep" / "Config.TOML", bot_token(OTHER_APP))

    assert [(one.source, one.application_id) for one in search(tmp_path)] == [
        (str(first), APP),
        (str(second), OTHER_APP),
    ]


@pytest.mark.parametrize(
    "name",
    [
        "node_modules/package/index.js",
        # Where Discord and the browsers keep the login of a person
        ".config/discord/settings.json",
        "AppData/Roaming/discord/settings.json",
        "Library/Application Support/discord/settings.json",
        "notes.md",
    ],
)
def test_packages_and_the_data_of_programs_are_left_out(tmp_path: Path, name: str):
    write(tmp_path / name, bot_token())

    assert search(tmp_path) == []


def test_a_virtual_environment_and_a_huge_file_are_left_out(tmp_path: Path):
    write(tmp_path / "env" / "pyvenv.cfg", "")
    write(tmp_path / "env" / "lib" / "settings.py", bot_token())
    write(tmp_path / "data.json", bot_token() + " " * MAX_SIZE)

    assert search(tmp_path) == []


def test_one_file_is_read_whatever_its_name(tmp_path: Path):
    assert len(search(write(tmp_path / "secrets", bot_token()))) == 1


@pytest.mark.posix
def test_a_pipe_does_not_hold_up_the_search(tmp_path: Path):
    os.mkfifo(tmp_path / ".env")
    (tmp_path / "gone.json").symlink_to(tmp_path / "nowhere")
    write(tmp_path / "settings.ini", bot_token())

    assert len(search(tmp_path)) == 1
