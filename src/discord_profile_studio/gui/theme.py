import tkinter as tk
from io import BytesIO
from tkinter import font as tkfont, ttk
from typing import Any, Final

from PIL import Image, ImageDraw

from discord_profile_studio.core.color import to_int
from discord_profile_studio.core.exceptions import ValidationError
from discord_profile_studio.core.logging import get
from discord_profile_studio.gui import fonts, shapes
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.scrollable import ScrollableFrame

# Every platform ships clam, and its elements take colours where the native ones ignore them
BASE: Final[str] = "clam"
DEFAULT: Final[str] = "dark"

HEADING_FONT: Final[str] = "DpsHeadingFont"
SMALL_FONT: Final[str] = "DpsSmallFont"
TITLE_FONT: Final[str] = "DpsTitleFont"
# What Tk's own widgets, menus and dialogs use
TK_FONTS: Final[tuple[str, ...]] = (
    "TkDefaultFont",
    "TkTextFont",
    "TkMenuFont",
    "TkHeadingFont",
    "TkCaptionFont",
    "TkSmallCaptionFont",
    "TkTooltipFont",
)

# How much of a corner is cut off
CUT: Final[int] = 6
SMALL_CUT: Final[int] = 4
ARROW: Final[tuple[int, int]] = (28, 12)
# Side of a checkbox and the room between it and its text
CHECK: Final[int] = 18
CHECK_GAP: Final[int] = 8
DIALOG_ICON: Final[int] = 44
# The middle of an image is tiled, and a widget takes as long to draw as it takes tiles
MIDDLE: Final[tuple[int, int]] = (256, 48)

# What a style can sit on besides text-only surfaces, each one also a palette key
SURFACES: Final[tuple[str, ...]] = ("Background", "Panel", "Sidebar", "Header")

# Fill, border and border width of a plate, for the listed widget states
type Look = tuple[str, str, int]
type States[T] = list[tuple[tuple[str, ...], T]]

# The steel, the gear and the paint of the app's icon. The gear's blurple is the accent until one is
# chosen, the paint marks the open tab whatever the accent is
DARK: Final[dict[str, str]] = {
    "background": "#161b26",
    "header": "#0e121a",
    "sidebar": "#10141d",
    "rail": "#1b2130",
    "panel": "#222a3b",
    "field": "#111622",
    "border": "#34405a",
    "text": "#e9edf6",
    "muted": "#a3aec6",
    "heading": "#ffffff",
    "disabled": "#6b7690",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "paint": "#3dd68c",
    "grid": "#29324a",
    "link": "#9aa8ff",
    "button": "#38445f",
    "button_hover": "#445273",
    "button_pressed": "#506087",
    "button_text": "#e9edf6",
    "button_disabled": "#273046",
    "icon": "#2f3a52",
    "icon_text": "#cfd7e8",
    "icon_hover": "#46546f",
    "hover": "#1f2635",
    "selected": "#28324a",
    "row_hover": "#1c2331",
    "row_selected": "#263049",
    "row_selected_hover": "#2d3956",
    "danger": "#c93437",
    "danger_hover": "#a12828",
    "error": "#ff9296",
    "problem": "#f23f43",
    "online": "#3ecf78",
    "scrollbar": "#3a4764",
    "scrollbar_hover": "#506087",
    "menu": "#10141d",
    "tooltip": "#080b11",
    "tooltip_text": "#e9edf6",
}

LIGHT: Final[dict[str, str]] = {
    "background": "#dfe4ee",
    "header": "#eef1f7",
    "sidebar": "#d0d8e6",
    "rail": "#e8ecf4",
    "panel": "#f8f9fc",
    "field": "#ffffff",
    "border": "#a9b4c9",
    "text": "#1f2738",
    "muted": "#414c62",
    "heading": "#0c111c",
    "disabled": "#8d98ad",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "paint": "#116e41",
    "grid": "#bcc6d8",
    "link": "#3a45c4",
    "button": "#c3cdde",
    "button_hover": "#b4c0d5",
    "button_pressed": "#a3b1c9",
    "button_text": "#1f2738",
    "button_disabled": "#dde3ed",
    "icon": "#cdd5e4",
    "icon_text": "#3a465e",
    "icon_hover": "#b4bfd3",
    "hover": "#d3dae8",
    "selected": "#c6cfe0",
    "row_hover": "#c7d0e0",
    "row_selected": "#bac5d9",
    "row_selected_hover": "#b0bcd2",
    "danger": "#c93437",
    "danger_hover": "#a12828",
    "error": "#b4232a",
    "problem": "#d22d39",
    "online": "#176b3a",
    "scrollbar": "#a9b5cb",
    "scrollbar_hover": "#8f9db7",
    "menu": "#ffffff",
    "tooltip": "#161b26",
    "tooltip_text": "#e9edf6",
}

# What an accent sits on, and the contrast that makes a shape visible there (WCAG 1.4.11)
ACCENT_ON: Final[tuple[str, ...]] = ("background", "panel", "field")
VISIBLE: Final[float] = 3

PALETTES: Final[dict[str, dict[str, str]]] = {"dark": DARK, "light": LIGHT}
THEMES: Final[tuple[str, ...]] = tuple(PALETTES)

# Replaces ttk's own walk, which sends the event in tree order. Widgets on a closed tab take as
# long to redraw as open ones, so they wait until the visible part of the window has changed
NOTIFY: Final[str] = """
proc ttk::ThemeChanged {} {
    set hidden [list]
    for {set queue .} {[llength $queue]} {set queue $next} {
        set next [list]
        foreach w $queue {
            if {[winfo viewable $w]} {event generate $w <<ThemeChanged>>} else {lappend hidden $w}
            lappend next {*}[winfo children $w]
        }
    }
    after idle [list ttk::HiddenThemeChanged $hidden]
}
proc ttk::HiddenThemeChanged {widgets} {
    foreach w $widgets {
        if {![winfo exists $w]} continue
        # Aqua drops the event of a widget that was never on the screen, unless it has an ID
        if {[tk windowingsystem] eq "aqua"} {winfo id $w}
        event generate $w <<ThemeChanged>>
    }
}
"""

log = get(__name__)


# The setting is free text, anything unknown falls back to dark
def resolve(name: str) -> str:
    key = name.strip().lower()
    return key if key in PALETTES else DEFAULT


# The colour as #rrggbb, nothing for the theme's own accent
def resolve_accent(text: str) -> str:
    try:
        chosen = f"#{to_int(text):06x}" if text.strip() else ""
    except ValidationError:
        log.warning("unknown accent colour %r, using the default", text)
        return ""

    return "" if chosen == DARK["accent"] else chosen


def palette(name: str, accent: str = "") -> dict[str, str]:
    colours = dict(PALETTES[resolve(name)])
    chosen = resolve_accent(accent)

    return colours | _accents(chosen, colours) if chosen else colours


# Name and accent; the theme is called dps-NAME, or dps-NAME-ACCENT once an accent is chosen
def in_use(root: tk.Misc) -> tuple[str, str]:
    used = ttk.Style(root).theme_use()

    if not used.startswith("dps-"):
        return DEFAULT, ""

    name, _, accent = used.removeprefix("dps-").partition("-")

    return name, accent


def current(root: tk.Misc) -> str:
    return in_use(root)[0]


def accent(root: tk.Misc) -> str:
    return in_use(root)[1]


def colours(root: tk.Misc) -> dict[str, str]:
    return palette(*in_use(root))


# A chosen accent can be any colour: it moves towards white or black until it stands out from the
# surfaces, and its text is the one of the two that reads better. The states of a pressed button
# move away from the text, so that only gets easier to read.
def _accents(chosen: str, base: dict[str, str]) -> dict[str, str]:
    away = "#ffffff" if luminance(base["background"]) < luminance(base["text"]) else "#000000"
    seen = chosen

    for step in range(1, 101):
        if all(contrast(seen, base[surface]) >= VISIBLE for surface in ACCENT_ON):
            break

        seen = mix(chosen, away, step / 100)

    text = max("#ffffff", "#000000", key=lambda ink: contrast(ink, seen))
    pressed = "#000000" if text == "#ffffff" else "#ffffff"

    return {
        "accent": seen,
        "accent_hover": mix(seen, pressed, 0.19),
        "accent_pressed": mix(seen, pressed, 0.32),
        "accent_text": text,
    }


def _channels(colour: str) -> tuple[int, int, int]:
    value = to_int(colour)
    return value >> 16, value >> 8 & 255, value & 255


def mix(first: str, second: str, share: float) -> str:
    pairs = zip(_channels(first), _channels(second), strict=True)
    return "#" + "".join(f"{round(a + (b - a) * share):02x}" for a, b in pairs)


# Relative luminance and contrast as WCAG 2 defines them
def luminance(colour: str) -> float:
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # noqa: PLR2004
        for c in (channel / 255 for channel in _channels(colour))
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


# Restyles an open window too: theme_use sends <<ThemeChanged>> to every widget
def apply(root: tk.Misc, name: str, accent: str = "") -> str:
    resolved = resolve(name)

    if resolved != name.strip().lower():
        log.warning("unknown theme %r, using %s", name, resolved)

    colours = palette(resolved, accent)
    style = ttk.Style(root)
    theme = prepare(root, resolved, accent)
    root.tk.eval(NOTIFY)
    style.theme_use(theme)
    _layouts(style)
    _fonts(root)
    _styles(style, colours)
    _options(root, colours)
    _dialog_icons(root, colours)

    for widget in (root, *_descendants(root)):
        _restyle(widget, colours)

    return resolved


# Draws the theme's images, the slow part of its first use, and leaves the window as it is
def prepare(root: tk.Misc, name: str, accent: str = "") -> str:
    theme = "-".join(filter(None, ("dps", resolve(name), resolve_accent(accent))))
    style = ttk.Style(root)

    # Elements belong to the theme and cannot be made twice.
    # shortcut: Tk cannot delete a theme, each accent tried keeps its images until the window closes
    if theme not in style.theme_names():
        settings = _elements(root, theme, palette(name, accent))
        style.theme_create(theme, parent=BASE, settings=settings)

    return theme


# The studio's own fonts at the platform's size, or the platform's font where they did not load
def _fonts(root: tk.Misc) -> None:
    default = tkfont.nametofont("TkDefaultFont", root=root)
    own = _has(root, fonts.TEXT)

    if own and str(default.cget("family")) != fonts.TEXT:
        for name in TK_FONTS:
            # Barlow is a little smaller than the platforms' fonts of the same size
            size = _step(int(tkfont.nametofont(name, root=root).cget("size")), 1)
            root.tk.call("font", "configure", name, "-family", fonts.TEXT, "-size", size)

    family, size = str(default.cget("family")), int(default.cget("size"))
    strong = (fonts.STRONG, "normal") if own and _has(root, fonts.STRONG) else (family, "bold")
    title = strong

    if own and _has(root, fonts.TITLE):
        title = (fonts.TITLE, "normal")
    elif own and _has(root, fonts.TITLE_FAMILY):
        title = (fonts.TITLE_FAMILY, "bold")

    _font(root, HEADING_FONT, strong[0], size, strong[1])
    _font(root, SMALL_FONT, family, _step(size, -1), "normal")
    _font(root, TITLE_FONT, title[0], round(size * 1.8), title[1])


# Negative sizes are pixels
def _step(size: int, by: int) -> int:
    return size + by if size > 0 else size - by


# X11 names the family of a weight that it has. macOS does too, but then shows the regular weight
def _has(root: tk.Misc, family: str) -> bool:
    found = str(root.tk.call("font", "actual", (family, 12), "-family"))
    x11 = str(root.tk.call("tk", "windowingsystem")) == "x11"
    return found == family or (x11 and found == family.removesuffix(" SemiBold"))


def _font(root: tk.Misc, name: str, family: str, size: int, weight: str) -> None:
    # Made in Tcl, a tkinter Font object would delete the font once it is garbage collected
    action = "configure" if name in tkfont.names(root) else "create"
    root.tk.call("font", action, name, "-family", family, "-size", size, "-weight", weight)


# The settings theme_create takes, so a theme can be made while another one is in use
def _elements(root: tk.Misc, theme: str, c: dict[str, str]) -> dict[str, Any]:
    made: dict[str, Any] = {}

    def add(
        name: str, rest: Image.Image, states: States[Image.Image], border: int, sticky: str
    ) -> None:
        looks = [
            (*state, _image(root, f"{theme}-{name}-{index}", image))
            for index, (state, image) in enumerate(states)
        ]
        options = {
            "border": border,
            "padding": 0,
            "width": 2 * border or rest.width,
            "height": 2 * border or rest.height,
            "sticky": sticky,
        }
        image = _image(root, f"{theme}-{name}", rest)
        made[name] = {"element create": ("image", image, *looks, options)}

    # One element per surface, with the surface in its corners: Tk copies the tiles of an opaque
    # image and blends those of a transparent one, which takes several times as long
    def box(
        name: str,
        rest: Look,
        states: States[Look],
        surfaces: tuple[str, ...],
        cut: int = CUT,
    ) -> None:
        # The line along a cut ends a little after it
        edge = cut + 1
        side = 2 * edge + 2
        width, height = (2 * edge + middle for middle in MIDDLE)
        drawn = [
            shapes.plate(side, side, cut, fill, border, line)
            for fill, border, line in (rest, *(look for _, look in states))
        ]

        for surface in surfaces:
            flat = Image.new("RGBA", (side, side), c[surface.lower()])
            blended = (Image.alpha_composite(flat, shape).convert("RGB") for shape in drawn)
            first, *others = (shapes.stretched(image, width, height, edge) for image in blended)
            looks = [(state, image) for (state, _), image in zip(states, others, strict=True)]
            add(f"{surface}.{name}", first, looks, edge, "nswe")

    def button(
        name: str,
        rest: Look,
        colours: tuple[str, str],
        ring: str,
        surfaces: tuple[str, ...],
    ) -> None:
        hover, pressed = colours
        idle = c["button_disabled"]
        box(
            name,
            rest,
            [
                (("disabled",), (idle, idle, 1)),
                (("focus", "pressed"), (pressed, ring, 2)),
                (("focus", "active"), (hover, ring, 2)),
                (("focus",), (rest[0], ring, 2)),
                (("pressed",), (pressed, pressed, 1)),
                (("active",), (hover, hover, 1)),
            ],
            surfaces,
        )

    # Clam shades its separator from the colour, which turns a dark one into a bright line
    add("Horizontal.line", Image.new("RGB", (MIDDLE[0], 1), c["border"]), [], 0, "nswe")

    normal, accent, danger = c["button"], c["accent"], c["danger"]
    plain = (c["button_hover"], c["button_pressed"])
    alarm = (danger, c["danger_hover"])
    button("Button.box", (normal, normal, 1), plain, c["text"], ("Background", "Panel", "Header"))
    button(
        "Accent.Button.box",
        (accent, accent, 1),
        (c["accent_hover"], c["accent_pressed"]),
        c["text"],
        ("Background", "Panel", "Header"),
    )
    # Only an outline until the pointer reaches it, the form's main button stays the loudest
    button("Danger.Button.box", (c["panel"], danger, 1), alarm, c["text"], ("Panel",))

    field = c["field"]
    box(
        "Field.box",
        (field, c["border"], 1),
        [
            (("disabled",), (c["button_disabled"], c["button_disabled"], 1)),
            (("invalid", "focus"), (field, c["error"], 2)),
            (("invalid",), (field, c["error"], 1)),
            (("focus",), (field, accent, 2)),
            (("hover",), (field, c["button_pressed"], 1)),
        ],
        SURFACES,
    )

    made["Background.Tab.box"] = _tab(root, theme, c)

    rest, chosen, hover = c["sidebar"], c["row_selected"], c["row_hover"]
    box(
        "Tool.box",
        (rest, rest, 1),
        [
            (("disabled",), (rest, rest, 1)),
            (("pressed",), (chosen, chosen, 1)),
            (("selected", "focus"), (chosen, accent, 2)),
            (("selected",), (chosen, chosen, 1)),
            (("active", "focus"), (hover, accent, 2)),
            (("focus",), (rest, accent, 2)),
            (("active",), (hover, hover, 1)),
        ],
        ("Sidebar",),
        SMALL_CUT,
    )

    over = c["row_selected_hover"]
    box(
        "Favourite.box",
        (rest, rest, 1),
        [
            (("selected", "focus"), (over, accent, 2)),
            (("focus",), (hover, accent, 2)),
            (("selected", "active"), (over, over, 1)),
            (("selected",), (chosen, chosen, 1)),
            (("active",), (hover, hover, 1)),
        ],
        ("Sidebar",),
        SMALL_CUT,
    )

    mark, idle = c["accent_text"], c["button_disabled"]
    over, pressed = c["accent_hover"], c["accent_pressed"]
    add(
        "Check.box",
        _checkbox((field, c["scrollbar_hover"], 1)),
        [
            (("disabled", "selected"), _checkbox((idle, normal, 1), c["disabled"])),
            (("disabled",), _checkbox((idle, normal, 1))),
            (("selected", "focus"), _checkbox((accent, c["text"], 2), mark)),
            (("selected", "pressed"), _checkbox((pressed, pressed, 1), mark)),
            (("selected", "active"), _checkbox((over, over, 1), mark)),
            (("selected",), _checkbox((accent, accent, 1), mark)),
            (("focus",), _checkbox((field, accent, 2))),
            (("pressed",), _checkbox((c["selected"], c["muted"], 1))),
            (("active",), _checkbox((field, c["muted"], 1))),
        ],
        0,
        "",
    )

    for name, colour in (("Field.arrow", c["muted"]), ("Button.arrow", c["button_text"])):
        idle = shapes.chevron(*ARROW, c["disabled"])
        add(name, shapes.chevron(*ARROW, colour), [(("disabled",), idle)], 0, "")

    return made


# The open tab has a brush stroke under its name instead of a box
def _tab(root: tk.Misc, theme: str, c: dict[str, str]) -> dict[str, Any]:
    left, right, bottom = shapes.STROKE_START + 4, shapes.STROKE_END + 4, shapes.STROKE + 2
    width, height = left + MIDDLE[0] + right, SMALL_CUT + MIDDLE[1] + bottom
    rest = Image.new("RGBA", (width, height), c["background"])

    def look(name: str, fill: str, border: str, *, painted: bool) -> str:
        image = rest.copy()
        image.alpha_composite(shapes.plate(width, height, SMALL_CUT, fill, border, 2))

        if painted:
            paint = shapes.stroke(width - 8, c["paint"])
            image.alpha_composite(paint, (4, height - bottom))

        return _image(root, f"{theme}-tab-{name}", image.convert("RGB"))

    flat, hover = c["background"], c["hover"]
    # While the stroke is on its way to the tab it is drawn over it, see components.tabs
    looks = [
        ("alternate", "selected", "focus", look("await", flat, c["accent"], painted=False)),
        ("alternate", "selected", look("bare", flat, flat, painted=False)),
        ("selected", "focus", look("focus", flat, c["accent"], painted=True)),
        ("selected", look("open", flat, flat, painted=True)),
        ("active", look("hover", hover, hover, painted=False)),
    ]
    options = {
        "border": (left, SMALL_CUT, right, bottom),
        "padding": 0,
        "width": left + right,
        "height": SMALL_CUT + bottom,
        "sticky": "nswe",
    }
    image = look("rest", flat, flat, painted=False)
    return {"element create": ("image", image, *looks, options)}


# With a tick in the given colour, the gap to the text is part of the image
def _checkbox(look: Look, tick: str | None = None) -> Image.Image:
    fill, border, line = look
    image = Image.new("RGBA", (CHECK + CHECK_GAP, CHECK), (0, 0, 0, 0))
    image.paste(shapes.plate(CHECK, CHECK, SMALL_CUT, fill, border, line))

    if tick is not None:
        scale = shapes.SCALE
        sheet = Image.new("RGBA", (image.width * scale, image.height * scale), (0, 0, 0, 0))
        points = [(x * scale, y * scale) for x, y in ((4.8, 9.4), (7.8, 12.4), (13.2, 6.2))]
        ImageDraw.Draw(sheet).line(points, fill=tick, width=2 * scale, joint="curve")
        image.alpha_composite(sheet.resize(image.size, Image.Resampling.BOX))

    return image


# Tk builds its question boxes on X11 itself, with these pictures: the gear with a sign on it
def _dialog_icons(root: tk.Misc, c: dict[str, str]) -> None:
    if root.tk.call("tk", "windowingsystem") != "x11":
        return

    for name, sign, fill, ink in (
        ("warning", icons.ALERT, c["accent"], c["accent_text"]),
        ("question", icons.QUESTION, c["accent"], c["accent_text"]),
        ("information", icons.INFORMATION, c["accent"], c["accent_text"]),
        ("error", icons.ALERT, c["danger"], "#ffffff"),
    ):
        picture = shapes.gear(DIALOG_ICON, fill)
        glyph = icons.draw(sign, DIALOG_ICON // 2, ink)
        picture.alpha_composite(glyph, (DIALOG_ICON // 4, DIALOG_ICON // 4))
        _image(root, f"::tk::icons::{name}", picture)


# Made in Tcl like the fonts, so an image lives as long as its window without a Python reference
def _image(root: tk.Misc, name: str, image: Image.Image) -> str:
    data = BytesIO()
    # Uncompressed where nothing is transparent, which is quicker to write and to read
    image.save(data, "PPM" if image.mode == "RGB" else "PNG")
    root.tk.call("image", "create", "photo", name, "-data", data.getvalue())
    return name


def _layouts(style: ttk.Style) -> None:
    for surface in SURFACES:
        prefix = "" if surface == "Background" else f"{surface}."

        text = _node("Entry.padding", _node("Entry.textarea"))
        style.layout(f"{prefix}TEntry", _node(f"{surface}.Field.box", text))

    # The look of a field around a text of several lines
    style.layout("Panel.Field.TFrame", _node("Panel.Field.box"))

    arrow = ("Field.arrow", {"side": "right", "sticky": ""})
    text = _node("Combobox.padding", _node("Combobox.textarea"))
    style.layout("TCombobox", _node("Background.Field.box", [arrow, *text]))
    style.layout("Panel.TCombobox", _node("Panel.Field.box", [arrow, *text]))

    label = _node("Button.padding", _node("Button.label"))
    style.layout("TButton", _node("Background.Button.box", label))
    style.layout("Accent.TButton", _node("Background.Accent.Button.box", label))

    for kind in ("", "Accent.", "Danger."):
        style.layout(f"Panel.{kind}TButton", _node(f"Panel.{kind}Button.box", label))

    for kind in ("", "Accent."):
        style.layout(f"Header.{kind}TButton", _node(f"Header.{kind}Button.box", label))

    # Tk's own file dialog on X11 is built with menubuttons
    arrow = ("Button.arrow", {"side": "right", "sticky": ""})
    label = _node("Menubutton.padding", _node("Menubutton.label"))
    style.layout("TMenubutton", _node("Background.Button.box", [arrow, *label]))
    style.layout("Header.TMenubutton", label)
    label = _node("Toolbutton.padding", _node("Toolbutton.label"))
    style.layout("Sidebar.Toolbutton", _node("Sidebar.Tool.box", label))
    style.layout("Topic.Toolbutton", _node("Sidebar.Tool.box", label))
    label = _node("Notebook.padding", _node("Notebook.label"))
    style.layout("TNotebook.Tab", _node("Background.Tab.box", label))

    tick = ("Check.box", {"side": "left", "sticky": ""})
    label = _node("Checkbutton.label")
    style.layout("TCheckbutton", _node("Checkbutton.padding", [tick, *label]))

    style.layout("Horizontal.TSeparator", _node("Horizontal.line"))
    style.layout("Favourite.TFrame", _node("Sidebar.Favourite.box"))
    # Covers a whole list row while its name is edited
    text = _node("Entry.padding", _node("Entry.textarea"))
    style.layout("Rename.TEntry", _node("Sidebar.Field.box", text))


def _node(name: str, children: list[Any] | None = None) -> list[Any]:
    options: dict[str, Any] = {"sticky": "nswe"}

    if children:
        options["children"] = children

    return [(name, options)]


def _styles(style: ttk.Style, c: dict[str, str]) -> None:
    _base(style, c)
    _buttons(style, c)
    _fields(style, c)
    _containers(style, c)
    _favourites(style, c)
    _surfaces(style, c)


def _base(style: ttk.Style, c: dict[str, str]) -> None:
    style.configure(
        ".",
        background=c["background"],
        foreground=c["text"],
        bordercolor=c["border"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        troughcolor=c["field"],
        fieldbackground=c["field"],
        selectbackground=c["accent"],
        selectforeground=c["accent_text"],
        insertcolor=c["text"],
        arrowcolor=c["muted"],
        focuscolor=c["accent"],
        font="TkDefaultFont",
    )
    style.map(".", foreground=[("disabled", c["disabled"])])
    style.configure("TLabel", background=c["background"], foreground=c["text"])
    style.configure("Muted.TLabel", foreground=c["muted"])
    style.configure("Error.TLabel", foreground=c["error"])
    style.configure("Heading.TLabel", foreground=c["heading"], font=HEADING_FONT)
    style.configure("Tooltip.TLabel", background=c["tooltip"], foreground=c["tooltip_text"])
    style.configure("TSeparator", background=c["border"])
    style.configure("Tooltip.TFrame", background=c["tooltip"])
    # Sits inside an empty entry, so it takes the entry's colours
    style.configure(
        "Placeholder.TLabel", background=c["field"], foreground=c["muted"], padding=(3, 0, 0, 0)
    )


def _filled(
    style: ttk.Style,
    name: str,
    colours: tuple[str, str, str, str],
    text: str,
    disabled: str,
) -> None:
    normal, hover, pressed, idle = colours
    # Light and dark colours flattened to the fill, clam would draw a bevel with them
    fill = [("disabled", idle), ("pressed", pressed), ("active", hover)]
    style.configure(
        name,
        background=normal,
        foreground=text,
        bordercolor=normal,
        lightcolor=normal,
        darkcolor=normal,
        focuscolor=normal,
        focusthickness=0,
        relief="flat",
        padding=(14, 9),
        anchor="center",
        width=-9,
    )
    style.map(
        name,
        background=fill,
        lightcolor=fill,
        darkcolor=fill,
        bordercolor=[("focus", "!disabled", text), *fill],
        foreground=[("disabled", disabled)],
    )


def _buttons(style: ttk.Style, c: dict[str, str]) -> None:
    idle = c["button_disabled"]
    secondary = (c["button"], c["button_hover"], c["button_pressed"], idle)
    _filled(style, "TButton", secondary, c["button_text"], c["disabled"])
    accent = (c["accent"], c["accent_hover"], c["accent_pressed"], idle)
    _filled(style, "Accent.TButton", accent, c["accent_text"], c["disabled"])
    danger = (c["panel"], c["danger"], c["danger_hover"], idle)
    _filled(style, "Panel.Danger.TButton", danger, c["error"], c["disabled"])
    style.map(
        "Panel.Danger.TButton",
        foreground=[
            ("disabled", c["disabled"]),
            ("pressed", c["accent_text"]),
            ("active", c["accent_text"]),
        ],
    )
    _filled(style, "TMenubutton", secondary, c["button_text"], c["disabled"])
    style.configure("TMenubutton", arrowcolor=c["button_text"], anchor="w", padding=(14, 9, 0, 9))

    rest = c["sidebar"]
    flat = [("disabled", rest), ("pressed", c["row_selected"]), ("active", c["row_hover"])]
    style.configure(
        "Sidebar.Toolbutton",
        background=rest,
        foreground=c["text"],
        padding=(10, 5),
        anchor="center",
    )
    style.map("Sidebar.Toolbutton", background=flat)
    # The guide's list of topics
    style.configure(
        "Topic.Toolbutton", background=rest, foreground=c["muted"], padding=(24, 4), anchor="w"
    )
    style.configure(
        "Section.Topic.Toolbutton", foreground=c["text"], font=HEADING_FONT, padding=(10, 6)
    )
    chosen = [("selected", c["row_selected"]), *flat]
    ink = [("selected", c["heading"]), ("active", c["text"])]
    style.map("Topic.Toolbutton", background=chosen, foreground=ink)

    style.configure(
        "TCheckbutton", background=c["background"], foreground=c["text"], padding=(2, 5)
    )
    style.map("TCheckbutton", background=[("active", c["background"])])


def _fields(style: ttk.Style, c: dict[str, str]) -> None:
    border = [("invalid", c["error"]), ("focus", c["accent"])]

    for name in ("TEntry", "TCombobox"):
        style.configure(
            name,
            fieldbackground=c["field"],
            background=c["field"],
            foreground=c["text"],
            insertcolor=c["text"],
            insertwidth=1,
            bordercolor=c["border"],
            lightcolor=c["field"],
            darkcolor=c["field"],
            arrowcolor=c["muted"],
            selectbackground=c["accent"],
            selectforeground=c["accent_text"],
            padding=(10, 9),
        )
        style.map(
            name,
            bordercolor=border,
            lightcolor=[("invalid", c["error"]), ("focus", c["accent"])],
            fieldbackground=[("disabled", c["background"])],
            foreground=[("disabled", c["disabled"])],
            arrowcolor=[("disabled", c["disabled"]), ("active", c["text"])],
            background=[("active", c["hover"]), ("pressed", c["hover"])],
        )

    # The ring shows the focus, a read-only combobox would also select its whole text
    style.map(
        "TCombobox",
        fieldbackground=[("disabled", c["background"]), ("readonly", c["field"])],
        selectbackground=[("readonly", c["field"])],
        selectforeground=[("readonly", c["text"])],
    )
    style.configure("Rename.TEntry", padding=(14, 0))
    style.configure("ComboboxPopdownFrame", relief="solid", borderwidth=1, bordercolor=c["border"])


def _containers(style: ttk.Style, c: dict[str, str]) -> None:
    style.configure("TFrame", background=c["background"])
    style.configure("TPanedwindow", background=c["background"])
    style.configure("Sash", sashthickness=6, gripcount=0, gripsize=0)

    style.configure(
        "TNotebook",
        background=c["background"],
        bordercolor=c["background"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        tabmargins=(0, 0, 0, 6),
    )
    style.configure(
        "TNotebook.Tab",
        background=c["background"],
        foreground=c["muted"],
        padding=(16, 6, 16, 11),
        font=HEADING_FONT,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", c["background"]), ("active", c["hover"])],
        foreground=[("selected", c["heading"]), ("active", c["text"])],
        # Clam raises the selected tab with these two
        padding=[],
        expand=[],
    )

    for orient, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
        # No arrows, a plain thumb in a flat trough
        style.layout(
            f"{orient}.TScrollbar",
            [
                (
                    f"{orient}.Scrollbar.trough",
                    {
                        "sticky": sticky,
                        "children": [(f"{orient}.Scrollbar.thumb", {"sticky": "nswe"})],
                    },
                ),
            ],
        )

    thumb = [("pressed", c["scrollbar_hover"]), ("active", c["scrollbar_hover"])]
    style.configure(
        "TScrollbar",
        background=c["scrollbar"],
        troughcolor=c["background"],
        bordercolor=c["background"],
        lightcolor=c["scrollbar"],
        darkcolor=c["scrollbar"],
        arrowsize=10,
        gripcount=0,
        gripsize=0,
    )
    style.map("TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)

    rail = c["rail"]
    style.configure("Rail.Vertical.TScrollbar", troughcolor=rail, bordercolor=rail)
    # A scrollbar with nothing to scroll keeps its room but shows no thumb
    for prefix, flat in (
        ("", c["background"]),
        ("Panel.", c["panel"]),
        ("Sidebar.", c["sidebar"]),
    ):
        style.configure(f"{prefix}Vertical.TScrollbar", troughcolor=flat, bordercolor=flat)
        idle = f"{prefix}Idle.Vertical.TScrollbar"
        style.configure(
            idle,
            background=flat,
            lightcolor=flat,
            darkcolor=flat,
            troughcolor=flat,
            bordercolor=flat,
        )
        style.map(idle, background=[], lightcolor=[], darkcolor=[])


def _favourites(style: ttk.Style, c: dict[str, str]) -> None:
    # selected marks the loaded favourite, active the row under the pointer or the keyboard
    row = [
        ("selected", "active", c["row_selected_hover"]),
        ("selected", c["row_selected"]),
        ("active", c["row_hover"]),
    ]
    rest = c["sidebar"]
    style.configure("Favourite.TFrame", background=rest)
    # Fills the inside of the row
    style.configure("FavouriteBody.TFrame", background=rest)
    style.map("FavouriteBody.TFrame", background=row)
    style.configure("Favourite.TLabel", background=rest, foreground=c["text"])
    style.map("Favourite.TLabel", background=row, foreground=[("selected", c["heading"])])
    style.configure("FavouriteTags.TLabel", background=rest, foreground=c["muted"], font=SMALL_FONT)
    style.map("FavouriteTags.TLabel", background=row)
    # The bar at the row's left edge, accent while loaded
    style.configure("FavouriteMarker.TFrame", background=rest)
    style.map("FavouriteMarker.TFrame", background=[("selected", c["accent"]), *row])


# Styles named after the surface under them, colours not set here come from the plain style
def _surfaces(style: ttk.Style, c: dict[str, str]) -> None:
    for prefix, kinds in (
        ("Panel", ("TFrame", "TLabel", "Muted.TLabel", "Error.TLabel", "Title.TLabel")),
        ("Rail", ("TFrame",)),
        ("Header", ("TFrame", "TLabel")),
        ("Sidebar", ("TFrame", "Muted.TLabel", "Heading.TLabel")),
    ):
        for kind in kinds:
            style.configure(f"{prefix}.{kind}", background=c[prefix.lower()])

    style.configure("Header.TLabel", foreground=c["muted"])
    # Only on macOS, where Tk's plain menu button takes no colours
    style.configure(
        "Header.TMenubutton",
        background=c["header"],
        foreground=c["text"],
        font=HEADING_FONT,
        padding=(10, 8),
        width=0,
    )
    style.map("Header.TMenubutton", background=[("active", c["row_selected"])])
    style.configure("Message.TLabel", background=c["header"], foreground=c["text"])
    style.configure("Message.Error.TLabel", background=c["header"], foreground=c["error"])
    style.configure(
        "Console.TLabel", background=c["header"], foreground=c["muted"], font=SMALL_FONT
    )
    style.configure("Panel.Title.TLabel", foreground=c["heading"], font=TITLE_FONT)
    panel = c["panel"]

    for kind in ("TEntry", "TCombobox"):
        style.configure(f"Panel.{kind}", padding=(12, 13))

    style.configure("Panel.TCheckbutton", background=panel)
    style.map("Panel.TCheckbutton", background=[("active", panel)])


def _options(root: tk.Misc, c: dict[str, str]) -> None:
    # Plain tk widgets: menus, the canvas behind scrolled frames, the dialogs of Tk on X11
    options = {
        "*Menu.background": c["menu"],
        "*Menu.foreground": c["text"],
        "*Menu.activeBackground": c["accent"],
        "*Menu.activeForeground": c["accent_text"],
        "*Menu.disabledForeground": c["disabled"],
        "*Menu.selectColor": c["text"],
        "*Menu.relief": "flat",
        "*Menu.activeBorderWidth": 0,
        "*Menu.borderWidth": 4,
        "*Toplevel.background": c["background"],
        "*Dialog.background": c["background"],
        "*Frame.background": c["background"],
        "*Canvas.background": c["background"],
        "*Label.background": c["background"],
        "*Label.foreground": c["text"],
        "*Button.background": c["button"],
        "*Button.foreground": c["button_text"],
        "*Button.activeBackground": c["button_hover"],
        "*Button.activeForeground": c["button_text"],
        "*Button.highlightBackground": c["background"],
        "*Entry.background": c["field"],
        "*Entry.foreground": c["text"],
        "*Entry.insertBackground": c["text"],
        "*Entry.selectBackground": c["accent"],
        "*Entry.selectForeground": c["accent_text"],
        "*Entry.highlightBackground": c["border"],
        "*Entry.highlightColor": c["accent"],
        "*Listbox.background": c["field"],
        "*Listbox.foreground": c["text"],
        "*Listbox.selectBackground": c["accent"],
        "*Listbox.selectForeground": c["accent_text"],
        "*Text.background": c["field"],
        "*Text.foreground": c["text"],
        "*Text.insertBackground": c["text"],
        "*Text.selectBackground": c["accent"],
        "*Text.selectForeground": c["accent_text"],
    }

    for pattern, value in options.items():
        root.option_add(pattern, value)


def _descendants(root: tk.Misc) -> list[tk.Misc]:
    found: list[tk.Misc] = []
    pending = list(root.winfo_children())

    while pending:
        widget = pending.pop()
        found.append(widget)
        pending.extend(widget.winfo_children())

    return found


# The option database only reaches widgets made after it changed
def _restyle(widget: tk.Misc, c: dict[str, str]) -> None:
    if isinstance(widget, tk.Menu):
        widget.configure(
            background=c["menu"],
            foreground=c["text"],
            activebackground=c["accent"],
            activeforeground=c["accent_text"],
            disabledforeground=c["disabled"],
            selectcolor=c["text"],
        )
    elif isinstance(widget, tk.Tk | tk.Toplevel):
        widget.configure(background=c["background"])
    elif isinstance(widget, ScrollableFrame):
        widget.recolour()
    elif isinstance(widget, ttk.Combobox):
        # Built on first use, its list is a plain Listbox; Aqua on Tk 9 uses a native menu
        popdown = widget.tk.call("ttk::combobox::PopdownWindow", widget)
        listbox = f"{popdown}.f.l"

        if not int(widget.tk.call("winfo", "exists", listbox)):
            return

        widget.tk.call(
            listbox,
            "configure",
            "-background",
            c["field"],
            "-foreground",
            c["text"],
            "-selectbackground",
            c["accent"],
            "-selectforeground",
            c["accent_text"],
        )
