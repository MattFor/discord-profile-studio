# Builds https://dps.mattfor.com from site/ and docs/ into dist/site: make site
import base64
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from html import escape
from pathlib import Path
from zipfile import ZipFile

# Comes with rich, which Typer needs
from markdown_it import MarkdownIt
from markdown_it.token import Token

from discord_profile_studio.gui.components.icons import ICONS

ROOT = Path(__file__).parents[1]
SITE = ROOT / "site"
OUT = ROOT / "dist" / "site"
SHORT = 30
ADDRESS = "https://dps.mattfor.com"
REPO = "https://github.com/MattFor/discord-profile-studio"
FONTS = ROOT / "src/discord_profile_studio/assets/fonts"
LATIN = "U+20-24F,U+2010-2027,U+2190-2193,U+20AC,U+2212"
OTHER = "U+250-52F,U+530-5FF,U+E00-EFF,U+10A0-10FF,U+1C90-1CBF,U+1E00-1EFF,U+3000-9FFF,U+AC00-D7AF"

# The page of each document, with the words for search engines
DOCS = {
    "window.md": (
        "guide.html",
        "Guide to the window",
        "Every part of the window: favourites, presence, widgets, profiles, GIFs and bot tokens.",
    ),
    "sources.md": (
        "programs.html",
        "Presences from other programs",
        "How a browser tab, a player, an AI agent or a script shows Discord Rich Presence.",
    ),
    "cli.md": (
        "commands.html",
        "Command line reference",
        "Every dps command, option and setting of Discord Profile Studio, with examples.",
    ),
}
MENU = {
    "guide.html": "Guide",
    "extension.html": "Browser extension",
    "customrp.html": "Why not CustomRP",
    "commands.html": "Commands",
}
PACKAGES = {
    "discord-profile-studio.xpi": "Firefox, Waterfox, LibreWolf",
    "discord-profile-studio-chrome.zip": "Chrome, Edge, Brave, Vivaldi, Opera",
}
# Half the height of a tooth. The middle of a gear is half as many units away as it has teeth
DEPTH = 0.42
LINES = "M-2.3 -1.6H2.3M-2.3 0H2.3M-2.3 1.6H.7"
# Icon -> the word beside it
PAGES = {
    "application": "Application",
    "text": "Text",
    "images": "Images",
    "party": "Party",
    "time": "Time",
    "buttons": "Buttons",
    "when": "Automatic",
}


def slug(text: str) -> str:
    return re.sub(r"[^\w-]", "", text.lower().replace(" ", "-"))


# A link between the documents stays on the site, any other file is in the repository
def address(link: str) -> str:
    if re.match(r"[a-z]+:|#", link):
        return link

    path, mark, part = link.partition("#")
    name = Path(path).name
    return (DOCS[name][0] if name in DOCS else f"{REPO}/blob/master/{name}") + mark + part


# The text of a document, and the list of its sections
def document(name: str) -> tuple[str, str]:
    parser = MarkdownIt("commonmark").enable("table")
    tokens = parser.parse((ROOT / "docs" / name).read_text(encoding="utf-8"))
    sections: list[tuple[int, str, str]] = []

    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            text = tokens[i + 1].content.replace("`", "")
            token.attrSet("id", slug(text))
            sections.append((int(token.tag[1]), text, slug(text)))

        for child in token.children or ():
            if child.type == "link_open":
                child.attrSet("href", address(str(child.attrGet("href"))))
            # An option does not break at its hyphens
            elif child.type == "code_inline" and len(child.content) <= SHORT:
                child.attrSet("class", "short")

    # A wide table scrolls in its own box on a phone
    def wrapped(kind: str, tag: str) -> list[Token]:
        return [Token(kind, "", 0, content=tag)]

    whole: list[Token] = []

    for token in tokens:
        if token.type == "table_open":
            whole += [*wrapped("html_block", '<div class="wide">'), token]
        elif token.type == "table_close":
            whole += [token, *wrapped("html_block", "</div>")]
        else:
            whole.append(token)

    # The first heading is the title
    links = "".join(
        f'<li class="level{level}"><a href="#{mark}">{escape(text)}</a></li>'
        for level, text, mark in sections[1:]
    )
    return parser.renderer.render(whole, parser.options, {}), links


def packages() -> str:
    subprocess.run([sys.executable, ROOT / "tools/extension.py"], cwd=ROOT, check=True)  # noqa: S603
    rows: list[str] = []

    for name, browsers in PACKAGES.items():
        file = OUT / "download" / name

        # The one for Firefox is in site/download, with the signature of Mozilla
        if not file.exists():
            shutil.copy(ROOT / "dist" / name, file)

        with ZipFile(file) as archive:
            version = json.loads(archive.read("manifest.json"))["version"]

        data = file.read_bytes()
        # Firefox installs its file on a click
        save = "" if name.endswith(".xpi") else " download"
        rows.append(
            f'<tr><td><a class="button strong" href="/download/{name}"{save}>'
            f"{name}</a></td>"
            f"<td>{browsers}</td><td>{version}, {len(data) / 1024:.0f}&nbsp;KB</td>"
            f"<td><code>{hashlib.sha256(data).hexdigest()}</code></td></tr>"
        )

    return "\n".join(rows)


def languages() -> str:
    found = json.loads((SITE / "languages/index.json").read_text(encoding="utf-8"))
    names = [("en", "English"), *((entry["code"], entry["name"]) for entry in found)]
    return "\n".join(
        f'<li><button type="button" lang="{code}" data-code="{code}" '
        f'aria-pressed="{str(code == "en").lower()}">{escape(name)}</button></li>'
        for code, name in names
    )


# A gear around 0, 0 whose teeth are as large on every gear, so that any two of them fit
def gear(teeth: int) -> str:
    root, tip = teeth / 2 - DEPTH, teeth / 2 + DEPTH

    # A tooth and the valley after it are one turn of place
    def at(radius: float, place: float) -> str:
        angle = math.tau * place / teeth
        return f"{radius * math.cos(angle):.2f} {radius * math.sin(angle):.2f}"

    drawn = "".join(
        f"L{at(tip, tooth - 0.17)}A{tip} {tip} 0 0 1 {at(tip, tooth + 0.17)}"
        f"L{at(root, tooth + 0.3)}A{root} {root} 0 0 1 {at(root, tooth + 0.7)}"
        for tooth in range(teeth)
    )
    return f"M{at(root, -0.3)}{drawn}Z"


def holes(count: int, away: float, radius: float) -> str:
    angles = (2 * math.pi * i / count for i in range(count))
    return "".join(
        f"M{away * math.cos(a) - radius:.2f} {away * math.sin(a):.2f}"
        f"a{radius} {radius} 0 1 0 {2 * radius} 0a{radius} {radius} 0 1 0 {-2 * radius} 0Z"
        for a in angles
    )


# Name, teeth, the way from the gear before it in degrees, and what is cut out
TRAIN = (
    ("large", 22, 0, holes(6, 6.6, 2.1) + holes(1, 0, 1.8)),
    ("logo", 12, -38, ""),
    ("small", 8, 62, holes(1, 0, 1.4)),
)


# The gears of the start page. Each one sits where its teeth fit those of the gear before it
def train() -> str:
    drawn: list[str] = []
    x, y, turn, before = 0.0, 0.0, 0.0, 0

    # Each gear turns against the one before it
    for sign, (name, teeth, degrees, inside) in zip((1, -1, 1), TRAIN, strict=True):
        way = math.radians(degrees)

        if before:
            x += (before + teeth) / 2 * math.cos(way)
            y += (before + teeth) / 2 * math.sin(way)
            passed = (way - turn) * before / math.tau
            turn = way + math.pi - (0.5 - passed) * math.tau / teeth

        half = teeth / 2 + DEPTH
        size = f"left:{x - half:.2f}em;top:{y - half:.2f}em;width:{2 * half:.2f}em"
        box = f'viewBox="{-half} {-half} {2 * half} {2 * half}"'
        drawn.append(
            f'<svg class="gear {name}" {box} style="{size}" data-teeth="{sign * teeth}">'
            f'<path fill-rule="evenodd" transform="rotate({math.degrees(turn):.2f})" '
            f'd="{gear(teeth)}{inside}"/></svg>'
        )
        before = teeth

        # The lines of the logo stay level
        if name == "logo":
            drawn.append(f'<svg class="gear lines" {box} style="{size}"><path d="{LINES}"/></svg>')

    return "\n".join(drawn)


# The pages of the Presence tab with the icons of the program
def rail() -> str:
    rows: list[str] = []

    for name, word in PAGES.items():
        lines = "".join(
            "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in (*path, *path[:1] * (len(path) == 1)))
            for path in ICONS[name]
        )
        chosen = name == "text"
        disc = f'path transform="translate(12 12) scale(4)" d="{gear(8)}"'
        disc = disc if chosen else 'circle cx="12" cy="12" r="17"'
        rows.append(
            f"<li{' class=open' * chosen}>"
            f'<svg viewBox="-6 -6 36 36" aria-hidden="true"><{disc} class="disc"/>'
            f'<path class="icon" d="{lines}"/></svg>'
            f'<span class="slot"><b data-word="{word}">{word}</b></span></li>'
        )

    return "\n".join(rows)


# The letters of the site in one small file, the other scripts in one that only their words load
def fonts() -> None:
    (OUT / "fonts").mkdir()

    for source, name in (
        ("StudioSans-Regular", "text"),
        ("StudioSans-SemiBold", "strong"),
        ("StudioTitle-SemiBold", "title"),
    ):
        for part, ranges in (("", LATIN), ("-more", OTHER)):
            if part and name == "title":
                continue

            command = ["uv", "run", "-q", "--no-project", "--with", "fonttools[woff]==4.60.1"]
            command += ["pyftsubset", FONTS / f"{source}.ttf", f"--unicodes={ranges}"]
            command += ["--flavor=woff2", "--layout-features=*"]
            command.append(f"--output-file={OUT}/fonts/{name}{part}.woff2")
            subprocess.run(command, check=True)  # noqa: S603

    shutil.copy(FONTS / "OFL.txt", OUT / "fonts")


# A new file has a new address, so a browser never mixes an old one with a new page
def mark(name: str) -> str:
    digest = hashlib.sha256((SITE / name).read_bytes()).digest()
    return f"/{name}?{base64.urlsafe_b64encode(digest)[:8].decode()}"


def page(path: str, title: str, description: str, body: str, head: str = "") -> None:
    place = "" if path == "index.html" else path
    menu = "\n".join(
        f'<a href="/{link}"{" aria-current=page" if link == path else ""}>{text}</a>'
        for link, text in MENU.items()
    )
    text = (SITE / "template.html").read_text(encoding="utf-8")

    for name, value in {
        "title": escape(title),
        "description": escape(description),
        "address": f"{ADDRESS}/{place}",
        "head": head,
        "menu": menu,
        "mark": gear(12),
        "lines": LINES,
        "body": body,
        "style": mark("style.css"),
        "gears": mark("gears.js"),
        "card": mark("card.js"),
        "start": mark("start.js"),
    }.items():
        text = text.replace(f"{{{{{name}}}}}", value)

    (OUT / path).write_text(text, encoding="utf-8")


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(
        SITE,
        OUT,
        ignore=lambda folder, _: ["pages", "template.html"] if folder == str(SITE) else [],
    )
    fonts()
    paths: list[str] = []
    fill = {"packages": packages(), "languages": languages(), "train": train(), "rail": rail()}

    for source in sorted((SITE / "pages").glob("*.html")):
        title, description, *lines = source.read_text(encoding="utf-8").split("\n")
        head, mark_, body = "\n".join(lines).rpartition("<!-- body -->")

        for name, value in fill.items():
            body = body.replace(f"{{{{{name}}}}}", value)

        page(source.name, title, description, body, head if mark_ else "")
        paths.append(source.name)

    for name, (path, title, description) in DOCS.items():
        text, links = document(name)
        body = (
            f'<div class="book"><nav aria-label="Sections"><ul>{links}</ul></nav>'
            f"<article>{text}</article></div>"
        )
        page(path, f"{title} - Discord Profile Studio", description, body)
        paths.append(path)

    places = ["" if path == "index.html" else path for path in paths]
    rows = "\n".join(f"  <url><loc>{ADDRESS}/{place}</loc></url>" for place in sorted(places))
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}\n</urlset>\n',
        encoding="utf-8",
    )
    print(f"{len(paths)} pages in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
