"""Check the files in site/languages against the texts of the window, and write their index.

--missing CODE prints the texts that a language lacks, as JSON to fill in.
"""

import ast
import hashlib
import json
import sys
from pathlib import Path

from discord_profile_studio.models.profile import CAPTIONS
from discord_profile_studio.storage.languages import ENGLISH, LANGUAGES, checked

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "discord_profile_studio"
FILES = ROOT / "site" / "languages"


def texts() -> list[str]:
    found: dict[str, None] = {}

    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue

            if node.func.id != "tr" or path.name == "language.py":
                continue

            # The one name stands for the captions
            if not isinstance(node.args[0], ast.Name):
                found[ast.literal_eval(node.args[0])] = None

    return [*found, *(caption for caption in CAPTIONS.values() if caption not in found)]


def read(code: str) -> dict[str, str]:
    path = FILES / f"{code}.json"
    return json.loads(path.read_text(encoding="utf-8"))["texts"] if path.is_file() else {}


# The order of the source, so a change of one text is one line of a diff
def write(code: str, translated: dict[str, str]) -> None:
    language = LANGUAGES[code]
    good = checked(translated)
    content = {
        "name": language.name,
        "english": language.english,
        "texts": {text: good[text] for text in texts() if text in good},
    }
    FILES.mkdir(parents=True, exist_ok=True)
    path = FILES / f"{code}.json"
    path.write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    wanted = texts()

    if sys.argv[1:2] == ["--missing"]:
        known = checked(read(sys.argv[2]))
        missing = {text: "" for text in wanted if text not in known}
        print(json.dumps(missing, ensure_ascii=False, indent=1))
        return 0

    index: list[dict[str, object]] = []

    for code, language in LANGUAGES.items():
        if code == ENGLISH:
            continue

        write(code, read(code))
        data = (FILES / f"{code}.json").read_bytes()
        done = len(json.loads(data)["texts"])
        index.append(
            {
                "code": code,
                "name": language.name,
                "english": language.english,
                "percent": 100 * done // len(wanted),
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

        if done < len(wanted):
            print(f"{code}: {len(wanted) - done} of {len(wanted)} texts missing")

    content = json.dumps(index, ensure_ascii=False, indent=1) + "\n"
    (FILES / "index.json").write_text(content, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
