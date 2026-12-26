# Builds https://dps.mattfor.com from site/ and docs/ into dist/site: make site
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
from html import escape
from pathlib import Path

# Comes with rich, which Typer needs
from markdown_it import MarkdownIt
from markdown_it.token import Token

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
    "customrp.html": "From CustomRP",
    "commands.html": "Commands",
}
PACKAGES = {
    "discord-profile-studio.xpi": "Firefox, Waterfox, LibreWolf",
    "discord-profile-studio-chrome.zip": "Chrome, Edge, Brave, Vivaldi, Opera",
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
    version = json.loads((ROOT / "extension/manifest.json").read_text("utf-8"))["version"]
    (OUT / "download").mkdir()
    rows: list[str] = []

    for name, browsers in PACKAGES.items():
        data = (ROOT / "dist" / name).read_bytes()
        (OUT / "download" / name).write_bytes(data)
        rows.append(
            f'<tr><td><a class="button strong" href="/download/{name}" download>{name}</a></td>'
            f"<td>{browsers}</td><td>{version}, {len(data) / 1024:.0f}&nbsp;KB</td>"
            f"<td><code>{hashlib.sha256(data).hexdigest()}</code></td></tr>"
        )

    return "\n".join(rows)


def languages() -> str:
    found = json.loads((SITE / "languages/index.json").read_text(encoding="utf-8"))
    names = [("en", "English"), *((entry["code"], entry["name"]) for entry in found)]
    return "\n".join(f'<li lang="{code}">{escape(name)}</li>' for code, name in names)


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
        "body": body,
        "style": mark("style.css"),
        "script": mark("card.js"),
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
    fill = {"packages": packages(), "languages": languages()}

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
