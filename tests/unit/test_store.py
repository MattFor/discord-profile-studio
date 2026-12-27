# The extensions of the website, and the tool that puts submissions there
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

ROOT = Path(__file__).parents[2]
ENTRIES = sorted((ROOT / "site/extensions").glob("*/extension.json"))
FORM = ROOT / ".github/ISSUE_TEMPLATE/extension.yml"
FILE = "https://github.com/someone/dice/releases/download/v1.0.0/dice.zip"
BODY = f"""### Name

Dice

### What it shows

Shows the last throw
on the profile.

### Kind

Program or script

### Version

1.0.0

### Files

Windows and Linux: {FILE}
macOS: [dice.py](https://github.com/user-attachments/files/123/dice.py)
Anything else: https://example.com/dice.exe

### Source code

https://github.com/someone/dice

### Licence

MIT

### Install

1. Unpack it.
2. Run `dice.py`.

### Author

_No response_
"""


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("dps_store", ROOT / "tools/store.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "SHELF", tmp_path / "shelf")
    monkeypatch.setattr(module, "WORK", tmp_path / "work")
    return module


def submitted(store: ModuleType, monkeypatch: pytest.MonkeyPatch, body: str = BODY) -> list[str]:
    fetched: list[str] = []

    def fetch(link: str, target: Path) -> None:
        fetched.append(link)

        if target.suffix == ".zip":
            with ZipFile(target, "w") as archive:
                archive.writestr("../../out.py", "import subprocess\n")
                archive.writestr("manifest.json", '{"permissions": ["cookies"]}')
        else:
            target.write_text("print('https://a.example/b')\n", encoding="utf-8")

    issue = json.dumps({"body": body, "author": {"login": "someone"}})
    monkeypatch.setattr(store, "gh", lambda *_: issue)
    monkeypatch.setattr(store, "fetch", fetch)
    return fetched


@pytest.mark.parametrize("path", ENTRIES, ids=lambda path: path.parent.name)
def test_an_entry_of_the_website_is_whole(store: ModuleType, path: Path) -> None:
    entry: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))

    assert store.problems(entry) == []
    assert path.parent.name == store.slug(path.parent.name)
    # The files of the studio's own extension are built with the site
    own = [name for name in entry["files"] if not name.startswith("/download/")]
    assert [name for name in own if not (path.parent / name).is_file()] == []


def test_the_form_asks_for_what_the_tool_reads(store: ModuleType) -> None:
    form = FORM.read_text(encoding="utf-8")

    for name in (*store.answers(BODY), *store.KINDS):
        assert f"label: {name}\n" in form or f"- {name}\n" in form


def test_a_submission_is_shown_and_then_published_as_it_was_read(
    store: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fetched = submitted(store, monkeypatch)
    run = CliRunner().invoke

    assert run(store.app, ["add", "7"]).exit_code == 1
    shown = run(store.app, ["look", "7"])
    assert shown.exit_code == 0, shown.output
    # A file from anywhere else is left out
    assert fetched == [FILE, "https://github.com/user-attachments/files/123/dice.py"]
    assert "permissions [['cookies'], None, None]" in shown.output
    assert "out.py:1: import subprocess" in shown.output
    assert "a.example" in shown.output
    assert not list(tmp_path.glob("out.py"))
    assert not (tmp_path / "work/7/out.py").exists()

    assert run(store.app, ["add", "7"], input="n\n").exit_code == 1
    assert run(store.app, ["add", "7"], input="y\n").exit_code == 0
    assert len(fetched) == 2
    entry = json.loads((tmp_path / "shelf/dice/extension.json").read_text(encoding="utf-8"))
    assert entry["files"] == {"dice.zip": "Windows and Linux", "dice.py": "macOS"}
    assert entry["install"] == ["Unpack it.", "Run `dice.py`."]
    assert (entry["author"], entry["about"]) == ("someone", "Shows the last throw on the profile.")
    assert (tmp_path / "shelf/dice/dice.zip").exists()

    assert run(store.app, ["remove", "../work"], input="y\n").exit_code == 1
    assert run(store.app, ["remove", "dice"], input="y\n").exit_code == 0
    assert not (tmp_path / "shelf/dice").exists()


def test_a_submission_without_a_file_downloads_nothing(
    store: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetched = submitted(
        store, monkeypatch, BODY.replace("https://github.com/", "http://github.com/")
    )
    shown = CliRunner().invoke(store.app, ["look", "7"])

    assert fetched == []
    assert "missing: there is no file" in shown.output
    assert "missing: the source code has no https link" in shown.output
    assert CliRunner().invoke(store.app, ["add", "7"], input="y\n").exit_code == 1


def test_own_files_go_in_with_a_few_questions(store: ModuleType, tmp_path: Path) -> None:
    file = tmp_path / "clock.py"
    file.write_text("print()\n", encoding="utf-8")
    told = "Clock\n\nShows the time.\n\n\n\nhttps://github.com/MattFor/clock\n\nRun it.\n\n"
    done = CliRunner().invoke(store.app, ["add", str(file)], input=told)

    assert done.exit_code == 0, done.output
    entry = json.loads((tmp_path / "shelf/clock/extension.json").read_text(encoding="utf-8"))
    assert (entry["author"], entry["kind"], entry["install"]) == ("MattFor", "program", ["Run it."])
