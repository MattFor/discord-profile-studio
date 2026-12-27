# Builds https://dps.mattfor.com from site/ and docs/ into dist/site: make site
import base64
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import asdict
from html import escape
from pathlib import Path
from typing import Any
from zipfile import ZipFile

# Comes with rich, which Typer needs
from markdown_it import MarkdownIt
from markdown_it.token import Token

from discord_profile_studio.gui.components.icons import ICONS
from discord_profile_studio.models import ActivityType, Favourite, Presence, Widget
from discord_profile_studio.models.profile import Profile
from discord_profile_studio.models.widget import FieldType
from discord_profile_studio.storage.document import from_text
from discord_profile_studio.storage.serializers import presence_from_dict
from discord_profile_studio.widgets.design import Stat, design as lay_out
from discord_profile_studio.widgets.display import Content, content

ROOT = Path(__file__).parents[1]
SITE = ROOT / "site"
OUT = ROOT / "dist" / "site"
SHORT = 30
ADDRESS = "https://dps.mattfor.com"
REPO = "https://github.com/MattFor/discord-profile-studio"
# The installers of the newest release start with this
FILES = f"{REPO}/releases/latest/download/Discord-Profile-Studio"
FONTS = ROOT / "src/discord_profile_studio/assets/fonts"
LATIN = "U+20-24F,U+2010-2027,U+2190-2193,U+20AC,U+2212"
OTHER = "U+250-52F,U+530-5FF,U+E00-EFF,U+10A0-10FF,U+1C90-1CBF,U+1E00-1EFF,U+3000-9FFF,U+AC00-D7AF"

# What an addon is, with its icon
KINDS = {"browser": ("Browser extension", "browser"), "program": ("Program", "terminal")}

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
# The icon of each section, and the picture of some. The first page also has a map of the window
CHAPTERS = {
    "requirements": ("check", ""),
    "start-the-window": ("terminal", ""),
    "the-three-panes": ("screen", ""),
    "the-favourites-list": ("favourite", ""),
    "the-presence-tab": ("application", "guide-presence"),
    "the-widgets-tab": ("widget", "guide-widgets"),
    "the-profile-tab": ("profile", "guide-profile"),
    "the-account-tab": ("key", ""),
    "show-and-stop-a-presence": ("time", ""),
    "favourite-gifs": ("images", "gifs"),
    "the-tray": ("tray", ""),
    "the-browser-extension": ("browser", ""),
    "desktop-players": ("music", ""),
    "ai-agents-mcp": ("terminal", ""),
    "another-program": ("copy", ""),
}
# Name, section, and the place in the picture: left, top, width and height, in pixels
MAP = (
    ("Menus", "menus-and-keys", 0, 0, 1120, 32),
    ("Favourites", "the-favourites-list", 8, 42, 215, 674),
    ("Presence", "the-presence-tab", 233, 42, 78, 42),
    ("Widgets", "the-widgets-tab", 313, 42, 80, 42),
    ("Profile", "the-profile-tab", 395, 42, 74, 42),
    ("Account", "the-account-tab", 471, 42, 76, 42),
    ("Pages of a tab", "the-presence-tab", 233, 97, 204, 618),
    ("Editor", "the-presence-tab", 437, 97, 335, 618),
    ("Preview", "the-three-panes", 780, 60, 340, 655),
    ("Console", "the-bottom-row", 0, 724, 530, 46),
    ("Presence buttons", "show-and-stop-a-presence", 530, 724, 370, 46),
    ("Save", "the-bottom-row", 900, 724, 220, 46),
)
MENU = {
    "customrp.html": "Why not CustomRP",
    "addons.html": "Addons",
    "commands.html": "Commands",
    "designs.html": "Designs",
    "guide.html": "Guide",
}
# The scripts of a page, which run each time it opens
SCRIPTS = {
    "index.html": ("card.js", "start.js"),
    "addons.html": ("addons.js",),
    **{path: ("book.js",) for path, *_ in DOCS.values()},
}
# The address of a part, its title and its text
HEADING = r'<h3 id="([^"]+)">(.*?)</h3>\s*(.*)'
# Half the height of a tooth. The middle of a gear is half as many units away as it has teeth
DEPTH = 0.42
LINES = "M-1.75 -1.2H1.75M-1.75 0H1.75M-1.75 1.2H.5"
# The gear in the icon of the program: its middle, and how much larger it is
MIDDLE, SCALE = (128, 130), 19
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
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    # The guide is in the window as well, and only there it needs to say so
    text = re.sub(r"\s+This guide\s+is also in the window: [^.]*\.", "", text)
    tokens = parser.parse(text)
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


# The files of the browser extension. The one for Firefox is in site/download, with the
# signature of Mozilla
def packages() -> None:
    subprocess.run([sys.executable, ROOT / "tools/extension.py"], cwd=ROOT, check=True)  # noqa: S603

    for file in (ROOT / "dist").glob("discord-profile-studio*.zip"):
        shutil.copy(file, OUT / "download")

    # Firefox looks here for a newer one
    signed = OUT / "download/discord-profile-studio.xpi"

    with ZipFile(signed) as archive:
        manifest = json.loads(archive.read("manifest.json"))

    update = {
        "version": manifest["version"],
        "update_link": f"{ADDRESS}/download/{signed.name}",
        "update_hash": f"sha256:{hashlib.sha256(signed.read_bytes()).hexdigest()}",
    }
    gecko = manifest["browser_specific_settings"]["gecko"]["id"]
    (OUT / "download/firefox-updates.json").write_text(
        json.dumps({"addons": {gecko: {"updates": [update]}}}, indent=2) + "\n", encoding="utf-8"
    )


# Text of other people: Markdown without HTML, and links to the web only
def prose(text: str) -> str:
    made = MarkdownIt("commonmark", {"html": False}).disable("image").renderInline(text)
    return re.sub(r'<a href="(?!https://)[^"]*">', "<a>", made)


# The addons by their folders in site/addons. The one that is a part of the studio is first, then
# the newest
def addons() -> dict[str, dict[str, Any]]:
    found = {
        path.parent.name: json.loads(path.read_text(encoding="utf-8"))
        for path in (SITE / "addons").glob("*/addon.json")
    }
    return dict(
        sorted(
            found.items(), key=lambda one: (one[0] == "now-playing", one[1]["added"]), reverse=True
        )
    )


# What an addon looks like on a profile, or its kind where the entry has no example
def example(entry: dict[str, Any]) -> str:
    if "card" not in entry:
        return bullet(KINDS[entry["kind"]][1], 0)

    return presence_card(presence_from_dict(entry["card"]))


def addon(name: str, entry: dict[str, Any]) -> str:
    return (
        f'<article class="plate design" data-kinds="{entry["kind"]}">'
        f'<div class="stage">{example(entry)}</div><div class="design-text">'
        f'<h3><a href="/addons/{name}.html">{escape(entry["title"])}</a></h3>'
        f'<p class="note">{KINDS[entry["kind"]][0]} by {escape(entry["author"])}</p>'
        f"<p>{prose(entry['about'])}</p>"
        f'<p class="buttons"><a class="button strong" href="/addons/{name}.html">Get it</a></p>'
        "</div></article>"
    )


def addon_page(name: str, entry: dict[str, Any]) -> str:
    rows: list[str] = []
    buttons: list[str] = []

    for i, (file, systems) in enumerate(entry["files"].items()):
        # A path is one of the site, a name one beside the entry
        link = file if file.startswith("/") else f"/addons/{name}/{file}"
        data = (OUT / link[1:]).read_bytes()
        # Firefox installs its file on a click
        save = "" if file.endswith(".xpi") else " download"
        size = f"{max(len(data) // 1024, 1)}&nbsp;KB"
        buttons.append(
            f'<li><a class="button{" strong" * (i == 0)}" href="{escape(link)}"{save}>Download</a>'
            f"<span>{escape(systems)}<small>{size}</small></span></li>"
        )
        rows.append(
            f"<tr><td>{escape(Path(link).name)}</td>"
            f"<td><code>{hashlib.sha256(data).hexdigest()}</code></td></tr>"
        )

    steps = "".join(f"<li>{prose(step)}</li>" for step in entry["install"])
    return (
        f'<section class="plate addon"><div class="addon-text">'
        f'<p class="note"><a href="/addons.html">Addons</a></p><h1>{escape(entry["title"])}</h1>'
        f'<p class="note">{KINDS[entry["kind"]][0]} by {escape(entry["author"])}, version '
        f'{escape(entry["version"])}, <a href="{escape(entry["source"])}">source code</a> under '
        f"{escape(entry['licence'])}</p>"
        f'<p>{prose(entry["about"])}</p><ul class="files">{"".join(buttons)}</ul></div>'
        f'<div class="stage">{example(entry)}</div></section>'
        f'<section><h2>Install</h2><ol class="steps">{steps}</ol>'
        '<p>It needs the <a href="/#install">studio</a> on the same computer.</p></section>'
        "<section><h2>Checksums</h2><p>The SHA-256 of each file, as it was reviewed:</p>"
        f'<div class="wide"><table>{"".join(rows)}</table></div>'
        f'<p>Report a problem with this addon <a href="{REPO}/issues">here</a>.</p></section>'
    )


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
    ("large", 16, 0, holes(6, 4.9, 1.5) + holes(1, 0, 1.3)),
    ("logo", 8, -33, ""),
    ("small", 6, 74, holes(1, 0, 1)),
)
# The gears on the footer. The first and the last one roll on its upper edge: these two angles are
# where the teeth of both fit it, and those of the gear between them too
FOOT = (
    ("logo", 8, 0, ""),
    ("small", 6, -8.86, holes(1, 0, 1)),
    ("large", 12, -5.88, holes(6, 3.3, 1.05) + holes(1, 0, 1)),
)


# What the parts of the window do, with an icon in the style of the program where it has none
SIGNS = {
    "browser": "M3 5h18v14H3zM3 9.500h18M6 7.200h.01M8.500 7.200h.01",
    "favourite": "M12 4l2.500 5.200 5.700.800-4.100 4 1 5.700"
    "-5.100-2.700-5.100 2.700"
    " 1-5.700-4.100-4 5.700-.800z",
    "widget": "M3 20h18M5.500 20v-6M10 20V5M14.500 20V9.500M19 20v-8",
    "profile": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z"
    "M4.500 20.500c.600-4 3.700-6 7.500-6s6.900 2 7.500 6",
    "terminal": "M5 7l5 5-5 5M12.500 17H19",
    "tray": "M3 14v5h18v-5h-5l-1.500 2.500h-5L8 14zM12 4v7M9 8.500l3 3 3-3",
    "cup": "M5 9h11v6a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 10.500h1.500a2.500 2.500 0 0 1 0 5H16"
    "M8.500 3.500v2.500M12.500 3.500v2.500",
    "check": "M5 12.500l4.500 4.500L19 7.500",
    "addon": "M4 8h4.200a2.300 2.300 0 1 1 3.600 0H16v4.200a2.300 2.300 0 1 1 0 3.600V20H4z",
    "key": "M11.500 12.500a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM11.500 12.500H21"
    "M17.500 12.500v4M21 12.500v3",
}
# In the order of the page. The first ones are ready to use, the last ones have more parts
DESIGNS = (
    ("side-b", "An album with its cover and a button for listeners."),
    ("night-train", "A long way home, with the time on board."),
    ("sourdough", "A loaf that needs until the evening."),
    ("night-harbour", "A game with a party, statistics and a whole profile."),
    ("comet-watch", "Nights outside, counted on a widget, and a profile to go with them."),
    ("greenhouse", "A green profile and a card without a clock."),
    ("reading-list", "The book of the week, and a goal for the year."),
    ("morning-run", "A run, and the kilometres of the month."),
    ("deep-work", "A friendly reason for a late answer."),
    ("film-night", "The film of the evening under Watching."),
    ("club-chess", "A tournament under Competing, with a link to the board."),
    ("side-project", "A project with a link to its source."),
)
HEADERS = {
    ActivityType.PLAYING: "Playing",
    ActivityType.LISTENING: "Listening to",
    ActivityType.WATCHING: "Watching",
    ActivityType.COMPETING: "Competing in",
}
CLOCKS = {ActivityType.LISTENING: "listening", ActivityType.WATCHING: "watching"}


# The brush and the hammer of the program's icon, without its gear and the mark on it
def tools() -> str:
    icon = (ROOT / "tools/icons/icon.svg").read_text(encoding="utf-8")
    paths = re.findall(r"<path[^>]*/>", icon)
    return "".join(path for path in paths if not re.search(r"#5865F2|transform", path))


# The logo of the site. The gear alone stays clear in a browser tab
def logo(*, alone: bool = False) -> str:
    x, y = MIDDLE
    box = f"{x - 90} {y - 90} 180 180" if alone else "0 0 256 256"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" class="mark" viewBox="{box}" '
        f'width="40" height="40" aria-hidden="true">{"" if alone else tools()}'
        f'<g transform="translate({x} {y}) scale({SCALE})">'
        f'<path data-teeth="8" fill="#5865f2" transform="rotate(22.5)" d="{gear(8)}"/>'
        f'<path fill="none" stroke="#fff" stroke-width=".75" stroke-linecap="round" d="{LINES}"/>'
        f"</g></svg>"
    )


# Gears in a row. Each one sits where its teeth fit those of the gear before it
def train(gears: tuple[tuple[str, int, float, str], ...]) -> str:
    drawn: list[str] = []
    x, y, turn, before = 0.0, 0.0, 0.0, 0

    # Each gear turns against the one before it
    for sign, (name, teeth, degrees, inside) in zip((1, -1, 1), gears, strict=True):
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

        # The lines of the logo stay level, and its tools are behind every gear
        if name == "logo":
            drawn.append(f'<svg class="gear lines" {box} style="{size}"><path d="{LINES}"/></svg>')
            left, top = x - MIDDLE[0] / SCALE, y - MIDDLE[1] / SCALE
            size = f"left:{left:.2f}em;top:{top:.2f}em;width:{256 / SCALE:.2f}em"
            box = 'viewBox="0 0 256 256"'
            drawn.insert(0, f'<svg class="gear tools" {box} style="{size}">{tools()}</svg>')

    return "\n".join(drawn)


# One tooth of the upper edge of the footer, as wide as a turn of a tooth on a gear
def rack() -> str:
    depth = 2 * DEPTH
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 {depth}" width="{math.pi}" '
        f'height="{depth}" preserveAspectRatio="none">'
        f'<path d="M0 0H.17L.3 {depth}H.7L.83 0H1V{depth}H0Z"/></svg>'
    )


def icon(name: str) -> str:
    if name in SIGNS:
        return SIGNS[name]

    return "".join(
        "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in (*path, *path[:1] * (len(path) == 1)))
        for path in ICONS[name]
    )


# A gear with an icon. Three of them, one below the other, are a train
def bullet(name: str, place: int) -> str:
    down = place % 2
    half = 4 + DEPTH
    return (
        f'<svg class="bullet" viewBox="{-half} {-half} {2 * half} {2 * half}" aria-hidden="true">'
        f'<path data-teeth="{-8 if down else 8}" d="{gear(8)}" transform="rotate({22.5 * down})"/>'
        f'<path class="icon" transform="scale(.19) translate(-12 -12)" d="{icon(name)}"/></svg>'
    )


# In the comparison: a gear with a tick, and a line for what is missing
YES = (
    '<svg class="yes" viewBox="-4.42 -4.42 8.84 8.84" role="img" aria-label="Yes">'
    f'<path d="{gear(8)}"/><path class="icon" d="M-1.700 .1L-.5 1.400 1.800-1.300"/></svg>'
)
NO = '<span class="no" role="img" aria-label="No"></span>'


# A part of the recording: its gear turns while the brush paints the line after it
def wheel(name: str) -> str:
    half = 4 + DEPTH
    box = f"{-half} {-half} {2 * half} {2 * half}"
    return (
        f'<svg class="wheel" viewBox="{box}" aria-hidden="true"><path d="{gear(8)}"/>'
        f'<path class="icon" transform="scale(.19) translate(-12 -12)" d="{icon(name)}"/></svg>'
    )


# A round brush that lies on the x axis, with the point of its hair at 0. The page bends the hair
BRUSH = (ROOT / "tools/brush.svg").read_text(encoding="utf-8")


# Both lower parts of a widget as the program lays them out. The page fills in the words
def layouts() -> str:
    stats: list[Stat] = [(str(place), FieldType.TEXT) for place in (1, 2, 3)]
    made = {"stats": lay_out(stats), "progress": lay_out([])}

    return json.dumps(
        {name: {at: asdict(part) for at, part in one.items()} for name, one in made.items()}
    )


# Pictures of a design come from the site itself
def picture(url: str) -> str:
    return escape(url.removeprefix(ADDRESS).replace(".png", ".svg"))


def presence_card(presence: Presence) -> str:
    kind = presence.activity_type
    game = kind is ActivityType.PLAYING
    top = HEADERS[kind] + ("" if game else f" {presence.name}")
    title, *lines = (
        (presence.name, presence.details, presence.state)
        if game
        else (presence.details, presence.state)
    )
    party = presence.party

    if party.maximum:
        lines[-1] += f" ({party.size} of {party.maximum})"

    small = presence.small_image.key
    clock = CLOCKS.get(kind, "playing")
    shown = [f"<p>{escape(line)}</p>" for line in lines]

    if presence.timestamps.mode != "none":
        shown.append(
            '<p class="card-time"><svg viewBox="0 0 24 24" width="12" height="12" '
            'aria-hidden="true">'
            f'<use href="/images/icons.svg#{clock}"></use></svg><span data-clock>0:00</span></p>'
        )

    return (
        f'<div class="card"><p class="card-top">{escape(top)}</p><div class="card-row">'
        f'<span class="card-picture"><img src="{picture(presence.large_image.key)}" width="64" '
        f'height="64" alt="" loading="lazy">'
        + (f'<img src="{picture(small)}" width="24" height="24" alt="">' if small else "")
        + f'</span><div class="card-lines"><p class="card-title">{escape(title)}</p>'
        + "".join(shown)
        + "</div></div>"
        + "".join(
            f'<a class="card-button" href="{escape(one.url)}" target="_blank" rel="noopener">'
            f"{escape(one.label)}</a>"
            for one in presence.buttons
        )
        + "</div>"
    )


def widget_card(widget: Widget) -> str:
    fields = {field.name: field for field in widget.fields}
    top, bottom = widget.surfaces["widget_top"], widget.surfaces["widget_bottom"]

    def part(name: str, *, exact: bool = False) -> Content:
        slot = (top.slots | bottom.slots).get(name)
        return content(slot, fields, exact=exact) if slot else Content()

    hero = top.layout == "widget_top_hero"
    image = part("hero_image.image" if hero else "contained_image.image").image
    lines: list[str] = []

    for name in ("subtitle_1", "subtitle_2"):
        label, text, sign = part(f"{name}.label"), part(f"{name}.text"), part(f"{name}.icon")
        mark = f' <img src="{picture(sign.image)}" width="16" height="16" alt="">' * bool(
            sign.image
        )

        if text.text:
            lines.append(
                f"<p>{f'{escape(label.text)}: ' * bool(label.text)}{escape(text.text)}{mark}</p>"
            )

    if bottom.layout == "widget_bottom_progress":
        done, most = (part(f"progress.{name}", exact=True).text for name in ("current", "max"))
        below = (
            f'<progress max="{most}" value="{done}" aria-label="{done} of {most}"></progress>'
            f'<p class="card-goal"><b>{escape(part("objective.name").text)}</b> '
            f"<span>{done}/{most}</span></p>"
            f"<p>{escape(part('objective.description').text)}</p>"
        )
    else:
        stats = (
            (part(f"stat_{i}.value").text, part(f"stat_{i}.label").text)
            for i in range(1, sum(name.endswith(".value") for name in bottom.slots) + 1)
        )
        below = "".join(
            f"<div><dt>{escape(name)}</dt><dd>{escape(value)}</dd></div>" for value, name in stats
        )
        below = f"<dl>{below}</dl>"

    return (
        f'<div class="card widget {"hero" if hero else "contained"}"><div class="card-head">'
        f'<img class="card-hero" src="{picture(image)}" alt="" loading="lazy">'
        f'<p class="card-top"><img src="{picture(widget.icon)}" width="16" height="16" alt=""> '
        f'{escape(widget.name)}</p><p class="card-title">{escape(part("title.text").text)}</p>'
        f'{"".join(lines)}</div><div class="card-foot">{below}</div></div>'
    )


def profile_card(profile: Profile, avatar: str) -> str:
    colours = (
        f"--one:{profile.primary_color};--two:{profile.accent_color};--top:{profile.banner_color}"
    )
    return (
        f'<div class="card profile" style="{escape(colours)}"><div class="banner"></div>'
        f'<img class="avatar" src="{avatar}" width="80" height="80" alt="" loading="lazy">'
        f'<p class="status">{escape(profile.status)}</p>'
        f'<p class="card-title">{escape(profile.display_name)}</p>'
        f'<p class="pronouns">{escape(profile.pronouns)}</p>'
        f'<p class="about">{escape(profile.about)}</p></div>'
    )


# Each design is a file for File > Import, and the program reads it here as it does there
def read(name: str) -> Favourite:
    [favourite] = from_text((SITE / "designs" / f"{name}.json").read_text(encoding="utf-8"))
    return favourite


def design(name: str, about: str) -> str:
    favourite = read(name)
    cards = [presence_card(favourite.presence), *map(widget_card, favourite.widgets)]
    kinds = ["widget"] * bool(favourite.widgets)

    if favourite.profile != Profile():
        cards.insert(0, profile_card(favourite.profile, f"/designs/{name}.svg"))
        kinds.append("profile")

    return (
        f'<article class="plate design" id="{name}" data-kinds="{" ".join(kinds)}">'
        f'<div class="stage">{"".join(cards)}</div><div class="design-text">'
        f"<h3>{escape(favourite.name[:1].upper() + favourite.name[1:])}</h3><p>{about}</p>"
        f'<p class="buttons"><a class="button strong" href="/designs/{name}.json" download>'
        "Download</a>"
        f'<a class="button" href="/designs/{name}.png" download>Picture</a></p></div></article>'
    )


# The pages of the Presence tab with the icons of the program
def rail() -> str:
    rows: list[str] = []

    for name, word in PAGES.items():
        chosen = name == "text"
        disc = f'path transform="translate(12 12) scale(4)" d="{gear(8)}"'
        disc = disc if chosen else 'circle cx="12" cy="12" r="17"'
        rows.append(
            f"<li{' class=open' * chosen}>"
            f'<svg viewBox="-6 -6 36 36" aria-hidden="true"><{disc} class="disc"/>'
            f'<path class="icon" d="{icon(name)}"/></svg>'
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


# The commands of the reference: each one is folded under its group, with its first sentence
def folded(text: str) -> str:
    lead, *parts = re.split(r"(?=<h2 )", text)
    groups: list[str] = []
    others: list[str] = []

    for part in parts:
        head, *commands = re.split(r"(?=<h3 )", part)
        rows: list[str] = []

        for command in commands:
            [(mark_, name, rest)] = re.findall(HEADING, command, re.S)
            group, _, last = name.rpartition(" ")
            usage = re.match(r"<p>(<code[^>]*>dps [^<]*</code>)</p>\s*", rest)
            rest = rest[usage.end() :] if usage else rest
            title = f"<span>{group}</span> {last}"
            rows.append(fold(mark_, title, rest, usage[1] if usage else ""))

        place = groups if ">dps " in head[: head.index("</h2>")] else others
        kind = "group" if rows else "group part"
        place.append(f'<section class="{kind}">{head}{"".join(rows)}</section>')

    box = search(
        "Search commands, options and settings", "No command, option or setting has these words."
    )
    return keys(f"{lead}{box}{''.join(groups)}{''.join(others)}")


def shot(name: str, about: str, width: int, height: int) -> str:
    return (
        f'<picture><source srcset="/images/{name}-light.webp" '
        f'media="(prefers-color-scheme: light)"><img src="/images/{name}.webp" '
        f'width="{width}" height="{height}" alt="{escape(about)}" loading="lazy"></picture>'
    )


# The window, with a link on each part of it
def window_map() -> str:
    width, height = 1120, 770
    spots = "".join(
        f'<a href="#{part}" style="left:{100 * x / width:.2f}%;top:{100 * y / height:.2f}%;'
        f'width:{100 * w / width:.2f}%;height:{100 * h / height:.2f}%"><span>{text}</span></a>'
        for text, part, x, y, w, h in MAP
    )
    picture_ = shot("guide", "The window of the studio", width, height)
    return (
        f'<div class="map" role="group" aria-label="Parts of the window">{picture_}{spots}</div>'
        '<p class="note">Click a part of the window to read about it.</p>'
    )


# The keys of the keyboard, outside of tags
def keys(text: str) -> str:
    found = r"(?<![\w>/-])((?:(?:Ctrl|Shift|Alt|Command)\+)+(?:F\d+|\w)|F(?:1|2|5|10))\b(?![^<]*>)"
    cells = re.sub(r"(<td>)([^<]+)(</td>)", lambda m: f"{m[1]} {m[2]}{m[3]}", text)
    return re.sub(
        found,
        lambda m: "+".join(f"<kbd>{key}</kbd>" for key in m[1].split("+")),
        cells,
    )


def search(what: str, none: str) -> str:
    return (
        f'<div class="search"><label class="field"><input type="search" id="find" '
        f'placeholder="{what}" autocomplete="off" aria-label="{what}"></label>'
        f'<output id="found" for="find"></output></div><p id="none" hidden>{none}</p>'
    )


# A part that opens, with its first sentence in the row. What starts with a list or a table has none
def fold(mark_: str, title: str, rest: str, usage: str = "") -> str:
    # The dots of a menu entry end no sentence
    about = re.match(r"<p>(.*?[.])(?:\s+(?=[^a-z\s])|(?=</p>))", rest, re.S)

    if about:
        rest = re.sub(r"^<p>\s*</p>\s*", "", f"<p>{rest[about.end() :]}")

    line = re.sub(r"</?a[^>]*>", "", about[1]) if about else ""
    return (
        f'<details class="plate fold" id="{mark_}"><summary><h3>{title}</h3>'
        f"{f'<p>{line}</p>' if line else ''}"
        '<p class="hit" hidden></p></summary><div class="fold-body"><div>'
        f"{f'<p class=usage>{usage}</p>' if usage else ''}{rest}</div></div></details>"
    )


# A document as chapters: each with its icon, some with a picture, and parts that open
def chapters(text: str, *, first: bool) -> str:
    lead, *parts = re.split(r"(?=<h2 )", text)
    drawn: list[str] = []

    for place, part in enumerate(parts):
        head, *others = re.split(r"(?=<h3 )", part)
        found = re.match(r'(<h2 id="([^"]+)">.*?</h2>)(.*)', head, re.S)

        if found is None:
            msg = f"not a section: {head[:80]}"
            raise ValueError(msg)

        title, mark_, rest = found.groups()
        sign, name = CHAPTERS[mark_]
        size = (500, 316) if name == "gifs" else (890, 480)
        picture_ = shot(name, "", *size) if name else ""
        inner = "".join(fold(*row) for other in others for row in re.findall(HEADING, other, re.S))
        drawn.append(
            f'<section class="plate chapter group"><div class="part"><header>'
            f"{bullet(sign, place % 2)}{title}</header>"
            f"{f'<div class=shot>{picture_}</div>' if name else ''}{rest}</div>{inner}</section>"
        )

    box = search("Search this page", "Nothing on this page has these words.")
    return keys(f"{lead}{box}{window_map() if first else ''}{''.join(drawn)}")


# A new file has a new address, so a browser never mixes an old one with a new page
def mark(name: str) -> str:
    digest = hashlib.sha256((SITE / name).read_bytes()).digest()
    return f"/{name}?{base64.urlsafe_b64encode(digest)[:8].decode()}"


# What a page says before the first release has another text after it
def released(body: str) -> str:
    asked = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", "tag", "--list", "v*"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    gone = "before" if asked.stdout else "released"
    body = re.sub(rf"<!-- {gone} -->.*?(?=<!-- (?:before|end) -->)", "", body, flags=re.DOTALL)

    return re.sub(r"<!-- (?:released|before|end) -->\n?", "", body)


# Changes with each file that an open page would keep
def build() -> str:
    files = [SITE / "template.html", SITE / "style.css", *sorted(SITE.glob("*.js"))]
    return hashlib.sha256(b"".join(file.read_bytes() for file in files)).hexdigest()[:8]


def page(path: str, title: str, description: str, body: str, head: str = "") -> None:
    place = "" if path == "index.html" else path
    here = Path(path).parts[0].removesuffix(".html")
    menu = "\n".join(
        f'<a href="/{link}"{" aria-current=page" if Path(link).stem == here else ""}>{text}</a>'
        for link, text in MENU.items()
    )
    text = (SITE / "template.html").read_text(encoding="utf-8")

    for name, value in {
        "title": escape(title),
        "description": escape(description),
        "address": f"{ADDRESS}/{place}",
        "head": head,
        "menu": menu,
        "logo": logo(),
        "foot": train(FOOT),
        "cup": f'<svg viewBox="2 2 20 20" aria-hidden="true"><path d="{SIGNS["cup"]}"/></svg>',
        "body": body,
        # In the page itself: a browser draws nothing until it has the style
        "style": (SITE / "style.css").read_text(encoding="utf-8"),
        "build": build(),
        "page": mark("page.js"),
        "scripts": " ".join(map(mark, SCRIPTS.get(path, ()))),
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
    (OUT / "images/gear.svg").write_text(logo(alone=True), encoding="utf-8")
    (OUT / "images/rack.svg").write_text(rack(), encoding="utf-8")
    fonts()
    paths: list[str] = []
    packages()
    shelf = addons()
    tiles = [addon(name, entry) for name, entry in shelf.items()]
    fill = {"languages": languages(), "train": train(TRAIN), "rail": rail(), "brush": BRUSH}
    fill |= {"layouts": layouts()}
    fill |= {"addons": "\n".join(tiles), "two addons": "\n".join(tiles[:2])}
    fill |= {"yes": YES, "no": NO, "files": FILES}
    made = {name: design(name, about) for name, about in DESIGNS}
    fill |= {"designs": "\n".join(made.values()), "some": "\n".join([*made.values()][:3])}

    for source in sorted((SITE / "pages").glob("*.html")):
        title, description, *lines = source.read_text(encoding="utf-8").split("\n")
        head, mark_, body = "\n".join(lines).rpartition("<!-- body -->")
        body = released(body)

        for name, value in fill.items():
            body = body.replace(f"{{{{{name}}}}}", value)

        body = re.sub(
            r"\{\{card ([\w-]+)\}\}", lambda found: presence_card(read(found[1]).presence), body
        )
        body = re.sub(
            r"\{\{bullet (\w+) (\d)\}\}", lambda found: bullet(found[1], int(found[2])), body
        )
        body = re.sub(r"\{\{wheel (\w+)\}\}", lambda found: wheel(found[1]), body)

        page(source.name, title, description, body, head if mark_ else "")
        paths.append(source.name)

    (OUT / "addons").mkdir(exist_ok=True)

    for name, entry in shelf.items():
        path = f"addons/{name}.html"
        title = f"{entry['title']} - Addon for Discord Profile Studio"
        page(path, title, entry["about"], addon_page(name, entry))
        paths.append(path)

    for name, (path, title, description) in DOCS.items():
        text, links = document(name)

        if name == "cli.md":
            text = folded(text)
            # The commands are first, and each one is under its group
            rows = re.findall(r'<li class="level2">.*?</li>', links)
            rows.sort(key=lambda row: ">dps " not in row)
            links = "".join(rows)
        else:
            text = chapters(text, first=name == "window.md")

        body = (
            f'<div class="book"><nav aria-label="Sections"><ul>{links}</ul></nav>'
            f"<article>{text}</article></div>"
        )
        page(path, f"{title} - Discord Profile Studio", description, body)
        paths.append(path)

    # The old addresses of the addons
    for name in ("extension.html", "extensions.html"):
        (OUT / name).write_text(
            '<!doctype html><meta charset="utf-8"><title>Addons</title>'
            '<meta http-equiv="refresh" content="0;url=/addons.html">'
            '<a href="/addons.html">Addons</a>\n',
            encoding="utf-8",
        )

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
