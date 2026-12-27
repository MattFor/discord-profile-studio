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

# Comes with rich, which Typer needs
from markdown_it import MarkdownIt
from markdown_it.token import Token

from discord_profile_studio.gui.components.icons import ICONS
from discord_profile_studio.models import ActivityType, Favourite, Presence, Widget
from discord_profile_studio.models.profile import Profile
from discord_profile_studio.storage.document import from_text
from discord_profile_studio.widgets.display import Content, content

ROOT = Path(__file__).parents[1]
SITE = ROOT / "site"
OUT = ROOT / "dist" / "site"
SHORT = 30
ADDRESS = "https://dps.mattfor.com"
REPO = "https://github.com/MattFor/discord-profile-studio"
FONTS = ROOT / "src/discord_profile_studio/assets/fonts"
LATIN = "U+20-24F,U+2010-2027,U+2190-2193,U+20AC,U+2212"
OTHER = "U+250-52F,U+530-5FF,U+E00-EFF,U+10A0-10FF,U+1C90-1CBF,U+1E00-1EFF,U+3000-9FFF,U+AC00-D7AF"

# What an extension runs in, with its icon
KINDS = {"browser": ("In the browser", "browser"), "program": ("On the desktop", "terminal")}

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
    "designs.html": "Designs",
    "extensions.html": "Extensions",
    "customrp.html": "Why not CustomRP",
    "commands.html": "Commands",
}
# The scripts of a page, which run each time it opens
SCRIPTS = {
    "index.html": ("card.js", "start.js"),
    **{path: ("book.js",) for path, *_ in DOCS.values()},
}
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


# The files of the studio's own extension. The one for Firefox is in site/download, with the
# signature of Mozilla
def packages() -> None:
    subprocess.run([sys.executable, ROOT / "tools/extension.py"], cwd=ROOT, check=True)  # noqa: S603

    for file in (ROOT / "dist").glob("discord-profile-studio*.zip"):
        shutil.copy(file, OUT / "download")


# Text of other people: Markdown without HTML, and links to the web only
def prose(text: str) -> str:
    made = MarkdownIt("commonmark", {"html": False}).disable("image").renderInline(text)
    return re.sub(r'<a href="(?!https://)[^"]*">', "<a>", made)


# An entry of the extensions, from its folder in site/extensions
def extension(path: Path) -> str:
    entry = json.loads(path.read_text(encoding="utf-8"))
    word, sign = KINDS[entry["kind"]]
    buttons: list[str] = []
    sums: list[str] = []

    for i, (name, systems) in enumerate(entry["files"].items()):
        # A path is one of the site, a name one beside the entry
        link = name if name.startswith("/") else f"/extensions/{path.parent.name}/{name}"
        data = (OUT / link[1:]).read_bytes()
        # Firefox installs its file on a click
        save = "" if name.endswith(".xpi") else " download"
        buttons.append(
            f'<li><a class="button{" strong" * (i == 0)}" href="{escape(link)}"{save}>Download</a>'
            f"<span>{escape(systems)}<small>{escape(Path(link).suffix[1:])}, "
            f"{max(len(data) // 1024, 1)}&nbsp;KB</small></span></li>"
        )
        sums.append(
            f"<li>{escape(Path(link).name)}<br><code>{hashlib.sha256(data).hexdigest()}</code></li>"
        )

    steps = "".join(f"<li>{prose(step)}</li>" for step in entry["install"])
    return (
        f'<article class="plate extension" id="{path.parent.name}" data-kinds="{entry["kind"]}">'
        f"{bullet(sign, 0)}"
        f'<div class="extension-text"><h2>{escape(entry["title"])}</h2>'
        f'<p class="note">{word}, by {escape(entry["author"])}, version {escape(entry["version"])}'
        f"</p><p>{prose(entry['about'])}</p>"
        f'<ul class="files">{"".join(buttons)}</ul></div>'
        f'<details class="fold"><summary>Install</summary><div class="fold-body"><div>'
        f"<ol>{steps}</ol></div></div></details>"
        f'<details class="fold"><summary>Source and checksums</summary>'
        f'<div class="fold-body"><div><p>{escape(entry["licence"])} licence, '
        f'<a href="{escape(entry["source"])}">source code</a>. SHA-256 of each file:</p>'
        f"<ul>{''.join(sums)}</ul></div></div></details></article>"
    )


# The one for browsers first, it is a part of the studio, then the newest
def extensions() -> str:
    def rank(path: Path) -> tuple[bool, str]:
        return path.parent.name == "browser", json.loads(path.read_text(encoding="utf-8"))["added"]

    found = sorted((SITE / "extensions").glob("*/extension.json"), key=rank, reverse=True)
    return "\n".join(map(extension, found))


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

        # The lines of the logo stay level, and its tools are behind every gear
        if name == "logo":
            drawn.append(f'<svg class="gear lines" {box} style="{size}"><path d="{LINES}"/></svg>')
            left, top = x - MIDDLE[0] / SCALE, y - MIDDLE[1] / SCALE
            size = f"left:{left:.2f}em;top:{top:.2f}em;width:{256 / SCALE:.2f}em"
            box = 'viewBox="0 0 256 256"'
            drawn.insert(0, f'<svg class="gear tools" {box} style="{size}">{tools()}</svg>')

    return "\n".join(drawn)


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


# A part of the recording: its gear turns while the brush of the logo paints the line after it
def wheel(name: str) -> str:
    half = 4 + DEPTH
    box = f"{-half} {-half} {2 * half} {2 * half}"
    # The brush without its handle, which stops behind the gear of the logo
    head = "".join(re.findall(r"<path[^>]*/>", tools())[1:4])
    return (
        f'<svg class="wheel" viewBox="{box}" aria-hidden="true"><path d="{gear(8)}"/>'
        f'<path class="icon" transform="scale(.19) translate(-12 -12)" d="{icon(name)}"/></svg>'
        f'<svg class="brush" viewBox="30 5 125 125" aria-hidden="true">'
        f'<path stroke="#6f7893" stroke-width="15" stroke-linecap="round" '
        'd="M70 71 146 147"/>'
        f"{head}</svg>"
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
            found = re.match(r'<h3 id="([^"]+)">(.*?)</h3>\s*(.*)', command, re.S)

            if found is None:
                msg = f"not a command: {command[:80]}"
                raise ValueError(msg)

            mark_, name, rest = found.groups()
            group, _, last = name.rpartition(" ")
            usage = re.match(r"<p>(<code[^>]*>dps [^<]*</code>)</p>\s*", rest)
            rest = rest[usage.end() :] if usage else rest
            about = re.match(r"<p>(.*?[.])(?:\s+(?=\S)|(?=</p>))", rest, re.S)

            if about is None:
                msg = f"{name} has no first sentence for its row"
                raise ValueError(msg)

            rest = re.sub(r"^<p>\s*</p>\s*", "", f"<p>{rest[about.end() :]}")
            rows.append(
                f'<details class="plate fold" id="{mark_}"><summary><h3><span>{group}</span> {last}'
                f"</h3><p>{re.sub(r'</?a[^>]*>', '', about[1])}</p>"
                '<p class="hit" hidden></p></summary><div class="fold-body"><div>'
                f"{f'<p class=usage>{usage[1]}</p>' if usage else ''}{rest}</div></div></details>"
            )

        place = groups if ">dps " in head[: head.index("</h2>")] else others
        place.append(f'<section class="group">{head}{"".join(rows)}</section>')

    search = (
        '<div class="search"><label class="field"><input type="search" id="find" '
        'placeholder="Search commands, options and settings" autocomplete="off" '
        'aria-label="Search commands, options and settings"></label>'
        '<output id="found" for="find"></output></div>'
        '<p id="none" hidden>No command, option or setting has these words.</p>'
    )
    return f"{lead}{search}{''.join(groups)}{''.join(others)}"


# A new file has a new address, so a browser never mixes an old one with a new page
def mark(name: str) -> str:
    digest = hashlib.sha256((SITE / name).read_bytes()).digest()
    return f"/{name}?{base64.urlsafe_b64encode(digest)[:8].decode()}"


# Changes with each file that an open page would keep
def build() -> str:
    files = [SITE / "template.html", SITE / "style.css", *sorted(SITE.glob("*.js"))]
    return hashlib.sha256(b"".join(file.read_bytes() for file in files)).hexdigest()[:8]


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
        "logo": logo(),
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
    fonts()
    paths: list[str] = []
    packages()
    fill = {"extensions": extensions(), "languages": languages(), "train": train(), "rail": rail()}
    fill |= {"yes": YES, "no": NO}
    made = {name: design(name, about) for name, about in DESIGNS}
    fill |= {"designs": "\n".join(made.values()), "some": "\n".join([*made.values()][:3])}

    for source in sorted((SITE / "pages").glob("*.html")):
        title, description, *lines = source.read_text(encoding="utf-8").split("\n")
        head, mark_, body = "\n".join(lines).rpartition("<!-- body -->")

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

    for name, (path, title, description) in DOCS.items():
        text, links = document(name)

        if name == "cli.md":
            text = folded(text)
            # The commands are first, and each one is under its group
            rows = re.findall(r'<li class="level2">.*?</li>', links)
            rows.sort(key=lambda row: ">dps " not in row)
            links = "".join(rows)

        body = (
            f'<div class="book"><nav aria-label="Sections"><ul>{links}</ul></nav>'
            f"<article>{text}</article></div>"
        )
        page(path, f"{title} - Discord Profile Studio", description, body)
        paths.append(path)

    # The old address of the extensions
    (OUT / "extension.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Extensions</title>'
        '<meta http-equiv="refresh" content="0;url=/extensions.html">'
        '<a href="/extensions.html">Extensions</a>\n',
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
