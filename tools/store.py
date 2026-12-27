# The extensions of the website: python tools/store.py, then look, add and remove
import hashlib
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, NoReturn
from urllib.parse import urlsplit
from zipfile import ZipFile, is_zipfile

import httpx
import platformdirs
import typer

ROOT = Path(__file__).parents[1]
SHELF = ROOT / "site/extensions"
REPO = "MattFor/discord-profile-studio"
WORK = Path(platformdirs.user_cache_dir("dps-store"))
MOST = 10 * 1024 * 1024
UNPACKED = 5 * MOST
TYPES = (".zip", ".xpi", ".py")
# Files that belong to the submission itself, or to a release of its repository
HOSTS = re.compile(
    r"https://(?:github\.com/user-attachments/files/\d+/[\w.-]+"
    r"|(?:github\.com|codeberg\.org)/[\w.-]+/[\w.-]+/releases/download/[\w.%+-]+/[\w.-]+)"
)
KINDS = {"Browser extension": "browser", "Program or script": "program"}
# Worth a look in the code of an extension, not wrong by itself
CALLS = re.compile(
    r"\b(eval|exec|Function|__import__|b64decode|atob|system|Popen|subprocess|socket|ctypes"
    r"|executeScript|cookies|webRequest|environ|keyring)\b"
)
app = typer.Typer(add_completion=False, no_args_is_help=False)


def fail(text: str) -> NoReturn:
    typer.secho(f"error {text}", fg="red", err=True)
    raise typer.Exit(1)


def gh(*command: str) -> str:
    done = subprocess.run(["gh", *command], capture_output=True, text=True, check=False)  # noqa: S603, S607

    if done.returncode:
        fail(done.stderr.strip())

    return done.stdout


# The answers of an issue form: a heading for each question
def answers(body: str) -> dict[str, str]:
    parts = re.split(r"^### (.+)$", body.replace("\r\n", "\n"), flags=re.M)[1:]
    pairs = zip(parts[::2], parts[1::2], strict=True)
    return {
        name.strip(): "" if text.strip() == "_No response_" else text.strip()
        for name, text in pairs
    }


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")


# Each line of the answer has the systems and a file: "Windows: https://…" or "Windows: [name](https://…)"
def files(text: str) -> dict[str, str]:
    found: dict[str, str] = {}

    for line in text.splitlines():
        link = HOSTS.search(line)

        if link:
            words = re.sub(r"\[[^\]]*\]\($", "", line[: link.start()]).strip(" :-*\t")
            found[link[0]] = words or "Every system"

    return found


def problems(entry: dict[str, Any]) -> list[str]:
    wrong = [
        f"{key} is empty" for key in ("title", "about", "version", "licence") if not entry[key]
    ]

    if not str(entry["source"]).startswith("https://"):
        wrong.append("the source code has no https link")
    if entry["kind"] not in KINDS.values():
        wrong.append("the kind is not one of the form")
    if not entry["install"]:
        wrong.append("there are no install steps")
    if not entry["files"]:
        wrong.append("there is no file from a GitHub or Codeberg release, or from the form")

    return [
        *wrong,
        *(
            f"{name} is no {', '.join(TYPES)}"
            for name in entry["files"]
            if Path(name).suffix not in TYPES
        ),
    ]


def fetch(link: str, target: Path) -> None:
    size = 0

    with (
        httpx.stream("GET", link, follow_redirects=True, timeout=30) as answer,
        target.open("wb") as out,
    ):
        answer.raise_for_status()

        for chunk in answer.iter_bytes():
            size += len(chunk)

            if size > MOST:
                msg = f"{link} is larger than {MOST // 1024 // 1024} MB"
                raise ValueError(msg)

            out.write(chunk)


# A submission as an entry of the shelf, with its files in the work folder. Nothing in them runs
def collect(number: int) -> tuple[dict[str, Any], Path]:
    issue = json.loads(gh("issue", "view", str(number), "-R", REPO, "--json", "body,author"))
    told = answers(issue["body"])
    links = files(told.get("Files", ""))
    folder = WORK / str(number)
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "files").mkdir(parents=True)
    names = {link: PurePosixPath(urlsplit(link).path).name for link in links}
    entry = {
        "title": told.get("Name", "")[:60],
        "author": (told.get("Author") or issue["author"]["login"])[:60],
        "about": " ".join(told.get("What it shows", "").split())[:400],
        "kind": KINDS.get(told.get("Kind", ""), ""),
        "version": told.get("Version", "")[:20],
        "licence": told.get("Licence", "")[:40],
        "source": told.get("Source code", ""),
        "added": datetime.now(UTC).date().isoformat(),
        "issue": number,
        "files": {names[link]: words[:120] for link, words in links.items()},
        "install": [
            step
            for line in told.get("Install", "").splitlines()
            if (step := re.sub(r"^\s*(?:\d+[.)]|[-*])\s+", "", line).strip())
        ],
    }

    if not problems(entry):
        for link, name in names.items():
            fetch(link, folder / "files" / name)

    (folder / "extension.json").write_text(
        json.dumps(entry, indent=2, ensure_ascii=False) + "\n", "utf-8"
    )
    return entry, folder


# What a reviewer has to know about a file before reading its code
def report(file: Path, code: Path) -> list[str]:
    data = file.read_bytes()
    lines = [f"{file.name}, {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}"]
    code.mkdir(parents=True)

    if is_zipfile(file):
        with ZipFile(file) as archive:
            infos = archive.infolist()

            if sum(info.file_size for info in infos) > UNPACKED:
                return [*lines, "  too large to unpack"]

            # extractall drops drive letters, leading slashes and ".." itself
            archive.extractall(code)
            lines += [f"  {info.file_size:>9} {info.filename}" for info in infos]
            names = set(archive.namelist())

            if file.suffix == ".xpi":
                lines.append(
                    f"  signed by Mozilla: {'yes' if 'META-INF/mozilla.rsa' in names else 'NO'}"
                )
    elif file.suffix == ".py":
        shutil.copy(file, code)
    else:
        lines.append("  is not the archive that its name says")

    for path in sorted(path for path in code.rglob("*") if path.is_file()):
        if path.name == "manifest.json":
            manifest = json.loads(path.read_text("utf-8"))
            asked = [
                manifest.get(key)
                for key in ("permissions", "host_permissions", "optional_host_permissions")
            ]
            scripts = [script.get("matches") for script in manifest.get("content_scripts", [])]
            lines.append(f"  permissions {asked}, scripts in {scripts}")

        try:
            text = path.read_text("utf-8")
        except UnicodeDecodeError:
            lines.append(f"  not text: {path.relative_to(code)}")
            continue

        hosts = sorted(
            {urlsplit(link).netloc for link in re.findall(r"https?://[^\s\"'`)>]+", text)}
        )

        if hosts:
            lines.append(f"  addresses in {path.relative_to(code)}: {', '.join(hosts)}")

        lines += [
            f"  {path.relative_to(code)}:{i}: {line.strip()[:110]}"
            for i, line in enumerate(text.splitlines(), 1)
            if CALLS.search(line)
        ][:40]

    return lines


def place(entry: dict[str, Any], sources: list[Path]) -> Path:
    if wrong := problems(entry):
        fail("; ".join(wrong))

    name = slug(entry["title"])

    if not name:
        fail("the title has no letters for a folder name")

    folder = SHELF / name

    if (folder / "extension.json").exists():
        old = json.loads((folder / "extension.json").read_text("utf-8"))
        typer.echo(f"{old['title']} {old['version']} by {old['author']} is there now.")
        typer.confirm(f"Replace it with {entry['version']} by {entry['author']}?", abort=True)
        shutil.rmtree(folder)

    folder.mkdir(parents=True)

    for source in sources:
        shutil.copyfile(source, folder / source.name)

    (folder / "extension.json").write_text(
        json.dumps(entry, indent=2, ensure_ascii=False) + "\n", "utf-8"
    )
    typer.secho(
        f"In {folder.relative_to(ROOT)}. It is on the website after the next publish.", fg="green"
    )
    return folder


@app.callback(invoke_without_command=True)
def overview(context: typer.Context) -> None:
    """List what waits for a review, and what the website has."""
    if context.invoked_subcommand:
        return

    waiting = json.loads(
        gh("issue", "list", "-R", REPO, "--label", "extension", "--json", "number,title,author")
    )
    typer.secho("Submitted" if waiting else "Nothing is submitted", bold=True)

    for issue in waiting:
        typer.echo(f"  {issue['number']:>4}  {issue['title']}, by {issue['author']['login']}")

    typer.secho("On the website", bold=True)

    for path in sorted(SHELF.glob("*/extension.json")):
        entry = json.loads(path.read_text("utf-8"))
        typer.echo(f"  {path.parent.name}  {entry['version']}, by {entry['author']}")


@app.command()
def look(number: int) -> None:
    """Download the files of a submission and show what is in them. Nothing runs."""
    try:
        entry, folder = collect(number)
    except (httpx.HTTPError, ValueError) as e:
        fail(str(e))

    typer.echo((folder / "extension.json").read_text("utf-8"))

    for text in problems(entry):
        typer.secho(f"missing: {text}", fg="yellow")

    for file in sorted((folder / "files").iterdir()):
        typer.echo("\n".join(report(file, folder / "code" / file.name)))

    typer.secho(f"\nThe code to read is in {folder / 'code'}", bold=True)


@app.command()
def add(
    target: Annotated[str, typer.Argument(help="Number of a submission after look, or a file.")],
    more: Annotated[list[Path] | None, typer.Argument(help="Other files of the same one.")] = None,
) -> None:
    """Put a submission or own files into site/extensions."""
    if target.isdigit():
        folder = WORK / target

        # The files that were read, not what the links have now
        if not (folder / "extension.json").exists():
            fail(f"run look {target} first, and read the code")

        entry = json.loads((folder / "extension.json").read_text("utf-8"))
        typer.confirm(
            f"Is the code of {entry['title']} {entry['version']} read and fine?", abort=True
        )
        place(entry, sorted((folder / "files").iterdir()))
        return

    paths = [Path(target), *(more or [])]

    if missing := [str(path) for path in paths if not path.is_file()]:
        fail(f"no file {', '.join(missing)}")

    typer.echo("The texts for the page. An empty line ends the install steps.")
    entry: dict[str, Any] = {
        "title": typer.prompt("Name"),
        "author": typer.prompt("Author", default="MattFor"),
        "about": typer.prompt("What it shows, in a sentence"),
        "kind": typer.prompt("Kind, browser or program", default="program"),
        "version": typer.prompt("Version", default="1.0.0"),
        "licence": typer.prompt("Licence", default="MIT"),
        "source": typer.prompt("Link of the source code"),
        "added": datetime.now(UTC).date().isoformat(),
        "files": {
            path.name: typer.prompt(f"{path.name} is for", default="Every system") for path in paths
        },
        "install": [],
    }

    while step := typer.prompt(
        f"Install step {len(entry['install']) + 1}", default="", show_default=False
    ):
        entry["install"].append(step)

    place(entry, paths)


@app.command()
def remove(name: str) -> None:
    """Take an extension off the website."""
    folder = SHELF / name

    if name != slug(name) or not (folder / "extension.json").exists():
        fail(f"no extension {name!r}")

    typer.confirm(f"Remove {name}? Git keeps its files.", abort=True)
    shutil.rmtree(folder)


if __name__ == "__main__":
    app()
