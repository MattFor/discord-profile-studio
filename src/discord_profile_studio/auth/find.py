import os
import re
from base64 import urlsafe_b64decode
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

# Of applications and bots. The login of a person is never looked for: Discord forbids programs to
# use one, and its files are in folders that the search leaves out
BOT_TOKEN = re.compile(r"(?<![\w.-])([\w-]{23,28})\.[\w-]{6}\.[\w-]{27,}(?![\w-])", re.ASCII)
APPLICATION_ID = re.compile(r"(?:client|app|application)[ _-]?id\W{1,6}(\d{17,20})\b", re.I)
CLIENT_SECRET = re.compile(r"client[ _-]?secret\W{1,6}([\w-]{32})(?![\w-])", re.I | re.ASCII)
COPIED_ID = re.compile(r"\d{17,20}", re.ASCII)
COPIED_SECRET = re.compile(r"[\w-]{32}", re.ASCII)

SUFFIXES = frozenset(
    (
        ".env",
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".ini",
        ".cfg",
        ".conf",
        ".txt",
        ".py",
        ".js",
        ".ts",
    )
)
# Packages, builds, and where macOS and Windows keep the data of programs
SKIPPED = frozenset(
    (
        "node_modules",
        "site-packages",
        "__pycache__",
        "build",
        "dist",
        "target",
        "Library",
        "AppData",
    )
)
MAX_SIZE = 1 << 20


@dataclass(frozen=True, slots=True)
class Found:
    # Where it was, as shown to the user
    source: str
    # Empty for a client secret with no ID beside it
    application_id: str
    # A bot token, or else a client secret
    bot: bool
    value: str = field(repr=False)


# A bot token starts with the ID of its bot. Empty when the text only has the shape of a token
def _bot_id(first: str) -> str:
    try:
        decoded = urlsafe_b64decode(first + "==")
    except ValueError:
        return ""

    return decoded.decode("ascii") if COPIED_ID.fullmatch(decoded.decode("latin-1")) else ""


def credentials(text: str, source: str) -> list[Found]:
    tokens = {match[0]: _bot_id(match[1]) for match in BOT_TOKEN.finditer(text)}
    found = [Found(source, bot, bot=True, value=token) for token, bot in tokens.items() if bot]
    named = APPLICATION_ID.search(text)
    application_id = named[1] if named else next((one.application_id for one in found), "")
    secrets = dict.fromkeys(match[1] for match in CLIENT_SECRET.finditer(text))

    return [*found, *(Found(source, application_id, bot=False, value=one) for one in secrets)]


def _files(root: Path) -> Iterator[Path]:
    if root.is_file():
        yield root
        return

    for folder, folders, names in os.walk(root):
        # A virtual environment holds packages only
        kept = [] if "pyvenv.cfg" in names else sorted(folders)
        folders[:] = [name for name in kept if name[0] != "." and name not in SKIPPED]

        for name in sorted(names):
            path = Path(folder, name)

            if name.startswith(".env") or path.suffix.lower() in SUFFIXES:
                yield path


# In a file, or in a folder and the folders in it
def search(root: Path) -> list[Found]:
    found: dict[str, Found] = {}

    for path in _files(root):
        try:
            # Not a pipe, which would wait for its other end
            if not path.is_file() or path.stat().st_size > MAX_SIZE:
                continue

            text = path.read_text("utf-8", errors="ignore")
        except OSError:
            continue

        for one in credentials(text, str(path)):
            found.setdefault(one.value, one)

    return list(found.values())
