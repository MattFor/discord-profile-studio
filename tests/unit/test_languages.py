import json
import subprocess
import sys
import tkinter as tk
from pathlib import Path

import httpx
import pytest

from discord_profile_studio import __version__
from discord_profile_studio.core import language
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components import language_dialog
from discord_profile_studio.gui.components.language_dialog import LanguageDialog
from discord_profile_studio.storage import languages

FILES = Path(__file__).parents[2] / "site" / "languages"
TEXTS = {"Save": "Zapisz", "Saved {name}": "Zapisano {name}"}


@pytest.fixture(autouse=True)
def stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(languages, "data_dir", lambda: tmp_path)
    return tmp_path / "languages"


def serve(monkeypatch: pytest.MonkeyPatch, response: httpx.Response | Exception) -> list[str]:
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))

        if isinstance(response, Exception):
            raise response

        return response

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(languages.httpx, "stream", client.stream)
    return asked


def test_a_language_brings_the_font_of_its_script(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(languages, "data_dir", lambda: tmp_path)
    given: dict[str, bytes | None] = {
        "fa.json": json.dumps({"texts": {"Save": "ذخیره"}}).encode(),
        "ar.ttf": languages.TRUETYPE + b"regular",
        "ar-strong.ttf": None,
    }
    asked: list[str] = []

    def get(address: str, _: float) -> bytes:
        name = address.rpartition("/")[2]
        asked.append(name)
        data = given[name]

        if data is None:
            msg = "no network"
            raise StorageError(msg)

        return data

    monkeypatch.setattr(languages, "_get", get)
    languages.install("fa")
    assert languages.load("fa") == {"Save": "ذخیره"}
    assert languages.outdated("fa")

    # The next start gets only what is missing. A page of an error is no font
    given["ar-strong.ttf"] = b"<html>"
    languages.install("fa")
    assert languages.outdated("fa")

    given["ar-strong.ttf"] = languages.TRUETYPE + b"strong"
    languages.install("fa")
    assert not languages.outdated("fa")
    assert asked.count("ar.ttf") == 1
    assert [path.read_bytes()[4:] for path in languages.font_files("ur")] == [b"regular", b"strong"]


def test_a_text_without_a_translation_stays_english():
    language.use(TEXTS)

    try:
        assert tr("Save") == "Zapisz"
        assert tr("Saved {name}", name="{x}") == "Zapisano {x}"
        assert tr("Close {name}", name="A") == "Close A"
    finally:
        language.use({})

    assert tr("Save") == "Save"


def test_an_installed_language_is_read_back(monkeypatch: pytest.MonkeyPatch):
    asked = serve(monkeypatch, httpx.Response(200, json={"texts": TEXTS}))
    assert languages.load("pl") == {}
    assert languages.outdated("pl")

    languages.install("pl")

    assert asked == ["https://dps.mattfor.com/languages/pl.json"]
    assert languages.load("pl") == TEXTS
    assert not languages.outdated("pl")
    assert not languages.outdated("en")


def test_a_file_of_another_version_is_outdated(stored: Path):
    stored.mkdir()
    (stored / "pl.json").write_text(json.dumps({"studio": "0.0.1", "texts": TEXTS}))

    assert languages.load("pl") == TEXTS
    assert languages.outdated("pl") is (__version__ != "0.0.1")


# format() reads attributes of a value, so a text must not name what the English one does not
@pytest.mark.parametrize("wrong", ["{other}", "{name.__class__}", "{name", "", 7, "no name"])
def test_a_text_with_other_values_is_left_out(wrong: object):
    assert languages.checked({"Saved {name}": wrong, "Save": "Zapisz"}) == {"Save": "Zapisz"}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={}),
        httpx.Response(200, content=b" " * (languages.MAX_BYTES + 1)),
        httpx.ConnectError("no network"),
    ],
)
def test_a_failed_download_installs_nothing(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response | Exception
):
    serve(monkeypatch, response)

    with pytest.raises(StorageError):
        languages.install("pl")

    assert not languages.installed("pl")


@pytest.mark.parametrize("content", ["{", "[]", '{"texts": 3}'])
def test_a_broken_file_is_an_error(stored: Path, content: str):
    stored.mkdir()
    (stored / "pl.json").write_text(content)

    with pytest.raises(StorageError):
        languages.load("pl")


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("pl_PL.UTF-8", "pl"),
        ("pt_BR", "pt-BR"),
        ("pt_PT@euro", "pt"),
        ("zh_TW", "zh-Hant"),
        ("zh_CN.UTF-8", "zh-Hans"),
        ("zh-Hant-TW", "zh-Hant"),
        ("zh-Hans-SG", "zh-Hans"),
        ("nb_NO", "no"),
        ("de_CH", "de-CH"),
        ("de_AT", "de"),
        ("en_GB", "en"),
        ("tlh", None),
        ("C.UTF-8", None),
        ("", None),
    ],
)
def test_a_locale_has_a_language(name: str, code: str | None):
    assert languages.match(name) == code


@pytest.mark.parametrize(
    ("variables", "code"),
    [
        ({"LANG": "pl_PL.UTF-8"}, "pl"),
        ({"LANG": "en_GB.UTF-8", "LC_MESSAGES": "fr_FR.UTF-8"}, "fr"),
        ({"LANG": "en_GB.UTF-8", "LC_ALL": "de_DE.UTF-8", "LC_MESSAGES": "fr_FR"}, "de"),
        ({"LANG": "en_GB.UTF-8", "LANGUAGE": "cs:en"}, "cs"),
        ({"LANG": "C", "LANGUAGE": "cs"}, None),
        ({}, None),
    ],
)
def test_linux_tells_its_language(
    monkeypatch: pytest.MonkeyPatch, variables: dict[str, str], code: str | None
):
    monkeypatch.setattr(languages.sys, "platform", "linux")

    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)

    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    assert languages.of_system() == code


@pytest.mark.parametrize(
    ("output", "code"),
    [
        ('(\n    "pl-PL",\n    "en-PL"\n)\n', "pl"),
        ('(\n    "zh-Hant-TW"\n)\n', "zh-Hant"),
        ("(\n    ja\n)\n", "ja"),
        ("", None),
    ],
)
def test_macos_tells_its_language(monkeypatch: pytest.MonkeyPatch, output: str, code: str | None):
    monkeypatch.setattr(languages.sys, "platform", "darwin")
    done = subprocess.CompletedProcess([], 0, stdout=output)
    monkeypatch.setattr(languages.subprocess, "run", lambda *_, **__: done)

    assert languages.of_system() == code


# On each system of the CI
def test_this_system_tells_a_language_or_none():
    assert languages.of_system() in {None, *languages.LANGUAGES}


# The constants of the window are read on import, so the language has to come before them
def test_the_window_starts_in_the_picked_language(tmp_path: Path):
    folder = tmp_path / "data" / "discord-profile-studio" / "languages"
    folder.mkdir(parents=True)
    texts = {"New favourite": "Nowy ulubiony", "Pronouns": "Zaimki", "Text": "Tekst"}
    (folder / "pl.json").write_text(json.dumps({"texts": texts}))
    probe = (
        "from pathlib import Path; from discord_profile_studio.storage import languages;"
        f"languages.data_dir = lambda: Path({str(folder.parent)!r});"
        "from discord_profile_studio.cli.commands import gui;"
        "from discord_profile_studio.gui import app;"
        "from discord_profile_studio.gui.editor.sections.rpc import PAGES;"
        "from discord_profile_studio.gui.editor.sections.profile import NAMES;"
        "print(app.NEW_NAME, NAMES['pronouns'], PAGES['text'])"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        check=True,
        env={**languages.os.environ, "DPS_LANGUAGE": "pl", "PYTHONIOENCODING": "utf-8"},
    )

    assert result.stdout.strip() == "Nowy ulubiony Zaimki Tekst"


# tools/languages.py leaves a wrong text out, so what is left has to hold
@pytest.mark.parametrize("code", [code for code in languages.LANGUAGES if code != "en"])
def test_each_file_of_the_website_is_usable(code: str):
    found = json.loads((FILES / f"{code}.json").read_text(encoding="utf-8"))

    assert languages.checked(found["texts"]) == found["texts"]
    assert found["name"] == languages.LANGUAGES[code].name

    # Each is a list to choose from, and two equal names would make a choice impossible
    for choices in (
        ("Playing", "Listening to", "Watching", "Competing in"),
        ("Name", "State", "Details"),
        ("Text", "Number", "Image", "Duration"),
        ("Kind", "Application", "Scopes", "Expires", "Access token"),
        (
            "None",
            "Since the presence started",
            "Since connecting to Discord",
            "Since the last update",
            "Local time of day",
            "Custom",
        ),
    ):
        names = [found["texts"].get(choice, choice) for choice in choices]
        assert len(set(names)) == len(names), names


@pytest.fixture
def dialog(root: tk.Tk) -> LanguageDialog:
    dialog = LanguageDialog(root, "en")
    dialog.build()
    return dialog


@pytest.mark.gui
def test_the_dialog_finds_a_language_by_each_of_its_names(dialog: LanguageDialog):
    assert dialog.list.size() == len(languages.offered())

    for wanted in ("polski", "Polish", "pl"):
        dialog.wanted.set(wanted)
        assert "pl" in [found.code for found in dialog.shown]

    dialog.wanted.set("nothing")
    dialog.pick()
    assert dialog.winfo_exists()


@pytest.mark.parametrize("system", ["linux", "win32", "darwin"])
def test_linux_offers_no_language_that_it_cannot_draw(monkeypatch: pytest.MonkeyPatch, system: str):
    monkeypatch.setattr(languages.sys, "platform", system)

    assert ("he" in languages.offered()) is (system != "linux")
    assert "ja" in languages.offered()


@pytest.mark.gui
def test_picking_downloads_the_file_once(
    root: tk.Tk, dialog: LanguageDialog, monkeypatch: pytest.MonkeyPatch
):
    def now(owner: tk.Misc, work: object, done: object) -> None:
        assert owner is dialog
        assert callable(work)
        assert callable(done)
        try:
            done(work())
        except StorageError as e:
            done(e)

    monkeypatch.setattr(language_dialog, "run_in_background", now)
    serve(monkeypatch, httpx.ConnectError("no network"))
    dialog.wanted.set("Polish")
    dialog.pick()
    assert "no network" in dialog.status.get()
    assert dialog.result is None

    asked = serve(monkeypatch, httpx.Response(200, json={"texts": TEXTS}))
    dialog.pick()
    assert dialog.result == "pl"
    assert len(asked) == 1

    again = LanguageDialog(root, "pl")
    again.build()
    again.pick()
    assert again.result == "pl"
    assert len(asked) == 1
