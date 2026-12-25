import tkinter as tk
from io import BytesIO
from tkinter import font as tkfont, ttk
from typing import Any, Final

from PIL import Image, ImageDraw

from discord_profile_studio.core.logging import get
from discord_profile_studio.gui import shapes
from discord_profile_studio.gui.components.scrollable import ScrollableFrame

# Every platform ships clam, and its elements take colours where the native ones ignore them
BASE: Final[str] = "clam"
DEFAULT: Final[str] = "dark"

HEADING_FONT: Final[str] = "DpsHeadingFont"
SMALL_FONT: Final[str] = "DpsSmallFont"
TITLE_FONT: Final[str] = "DpsTitleFont"

RADIUS: Final[int] = 10
SMALL_RADIUS: Final[int] = 8
ARROW: Final[tuple[int, int]] = (28, 12)
# Side of a checkbox and the room between it and its text
CHECK: Final[int] = 18
CHECK_GAP: Final[int] = 8
# The stretched middle of an image is tiled, a wide one keeps large widgets quick to draw
MIDDLE: Final[int] = 32

# What a style can sit on besides text-only surfaces, each one also a palette key
SURFACES: Final[tuple[str, ...]] = ("Background", "Panel", "Sidebar")

# Fill, border and border width of a rounded box, for the listed widget states
type Look = tuple[str, str, int]
type States[T] = list[tuple[tuple[str, ...], T]]

# Surfaces go from the darkest list to the lightest form, blurple is the one accent
DARK: Final[dict[str, str]] = {
    "background": "#1a1b1f",
    "sidebar": "#141519",
    "rail": "#1e1f22",
    "panel": "#25272e",
    "field": "#121317",
    "border": "#2b2d34",
    "text": "#eef0f3",
    "muted": "#a1a7b3",
    "heading": "#ffffff",
    "disabled": "#6b707c",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "button": "#40434e",
    "button_hover": "#4b4f5b",
    "button_pressed": "#565a67",
    "button_text": "#eef0f3",
    "button_disabled": "#2c2e35",
    "icon": "#313338",
    "icon_text": "#dbdee1",
    "marker": "#ffffff",
    "hover": "#212329",
    "selected": "#2c2e35",
    "selected_hover": "#33363e",
    "row_hover": "#212329",
    "row_selected": "#2c2e35",
    "row_selected_hover": "#33363e",
    "danger": "#c93437",
    "danger_hover": "#a12828",
    "error": "#ff9296",
    "problem": "#f23f43",
    "add": "#3ecf78",
    "add_active": "#1f8b4c",
    "scrollbar": "#3a3d47",
    "scrollbar_hover": "#4b4f5b",
    "menu": "#121317",
    "tooltip": "#0d0e11",
    "tooltip_text": "#eef0f3",
}

LIGHT: Final[dict[str, str]] = {
    "background": "#eceef2",
    "sidebar": "#e0e3e9",
    "rail": "#e5e8ed",
    "panel": "#f9fafb",
    "field": "#ffffff",
    "border": "#c5c9d1",
    "text": "#2b2d33",
    "muted": "#505560",
    "heading": "#0f1013",
    "disabled": "#9a9fa9",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "button": "#d7dae1",
    "button_hover": "#cbcfd8",
    "button_pressed": "#bec3ce",
    "button_text": "#2b2d33",
    "button_disabled": "#e6e8ec",
    "icon": "#cfd3db",
    "icon_text": "#3a3d45",
    "marker": "#1a1b1f",
    "hover": "#e2e5ea",
    "selected": "#d5d9e0",
    "selected_hover": "#cbd0d9",
    "row_hover": "#d6dae2",
    "row_selected": "#cdd2db",
    "row_selected_hover": "#c6cbd5",
    "danger": "#c93437",
    "danger_hover": "#a12828",
    "error": "#b4232a",
    "problem": "#d22d39",
    "add": "#176b3a",
    "add_active": "#1f8b4c",
    "scrollbar": "#bcc1cb",
    "scrollbar_hover": "#a3a9b5",
    "menu": "#ffffff",
    "tooltip": "#1a1b1f",
    "tooltip_text": "#eef0f3",
}

PALETTES: Final[dict[str, dict[str, str]]] = {"dark": DARK, "light": LIGHT}
THEMES: Final[tuple[str, ...]] = tuple(PALETTES)

log = get(__name__)


# The setting is free text, anything unknown falls back to dark
def resolve(name: str) -> str:
    key = name.strip().lower()
    return key if key in PALETTES else DEFAULT


def palette(name: str) -> dict[str, str]:
    return dict(PALETTES[resolve(name)])


def current(root: tk.Misc) -> str:
    used = ttk.Style(root).theme_use()
    return used.removeprefix("dps-") if used.startswith("dps-") else DEFAULT


# Restyles an open window too: theme_use sends <<ThemeChanged>> to every widget
def apply(root: tk.Misc, name: str) -> str:
    resolved = resolve(name)

    if resolved != name.strip().lower():
        log.warning("unknown theme %r, using %s", name, resolved)

    colours = PALETTES[resolved]
    style = ttk.Style(root)
    theme = f"dps-{resolved}"

    fresh = theme not in style.theme_names()

    if fresh:
        style.theme_create(theme, parent=BASE)

    style.theme_use(theme)

    # Elements belong to the theme and cannot be made twice
    if fresh:
        _elements(root, style, theme, colours)
        _layouts(style)

    _fonts(root)
    _styles(style, colours, tkfont.nametofont("TkDefaultFont", root=root).metrics("linespace"))
    _options(root, colours)

    for widget in (root, *_descendants(root)):
        _restyle(widget, colours)

    return resolved


# Derived from the platform's default font, so they follow its family and size
def _fonts(root: tk.Misc) -> None:
    default = tkfont.nametofont("TkDefaultFont", root=root)
    family, size = str(default.cget("family")), int(default.cget("size"))
    # Negative sizes are pixels, one step smaller is one closer to zero
    small = size - 1 if size > 0 else size + 1
    _font(root, HEADING_FONT, family, size, "bold")
    _font(root, SMALL_FONT, family, small, "normal")
    _font(root, TITLE_FONT, family, size * 2, "bold")


def _font(root: tk.Misc, name: str, family: str, size: int, weight: str) -> None:
    # Made in Tcl, a tkinter Font object would delete the font once it is garbage collected
    action = "configure" if name in tkfont.names(root) else "create"
    root.tk.call("font", action, name, "-family", family, "-size", size, "-weight", weight)


def _elements(root: tk.Misc, style: ttk.Style, theme: str, c: dict[str, str]) -> None:
    def add(
        name: str, rest: Image.Image, states: States[Image.Image], border: int, sticky: str
    ) -> None:
        looks = [
            (*state, _image(root, f"{theme}-{name}-{index}", image))
            for index, (state, image) in enumerate(states)
        ]
        style.element_create(
            name,
            "image",
            _image(root, f"{theme}-{name}", rest),
            *looks,
            border=border,
            padding=0,
            width=2 * border or rest.width,
            height=2 * border or rest.height,
            sticky=sticky,
        )

    def box(name: str, rest: Look, states: States[Look], radius: int = RADIUS) -> None:
        side = 2 * radius + MIDDLE

        def draw(look: Look) -> Image.Image:
            fill, border, line = look
            return shapes.rounded(side, side, radius, fill, border, line)

        add(name, draw(rest), [(state, draw(look)) for state, look in states], radius, "nswe")

    def button(name: str, rest: Look, colours: tuple[str, str], ring: str) -> None:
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
        )

    # Lies under the rounded shape, so its corners show the surface and not the style's colour
    for surface in SURFACES:
        flat = Image.new("RGBA", (MIDDLE, MIDDLE), c[surface.lower()])
        add(f"{surface}.fill", flat, [], 1, "nswe")

    # Clam shades its separator from the colour, which turns a dark one into a bright line
    for orient, size in (("Horizontal", (MIDDLE, 1)), ("Vertical", (1, MIDDLE))):
        add(f"{orient}.line", Image.new("RGBA", size, c["border"]), [], 0, "nswe")

    normal, accent, danger = c["button"], c["accent"], c["danger"]
    plain = (c["button_hover"], c["button_pressed"])
    alarm = (danger, c["danger_hover"])
    button("Button.box", (normal, normal, 1), plain, c["text"])
    button(
        "Accent.Button.box",
        (accent, accent, 1),
        (c["accent_hover"], c["accent_pressed"]),
        c["text"],
    )
    button("Danger.Button.box", (danger, danger, 1), (alarm[1], alarm[1]), c["text"])
    # Only an outline until the pointer reaches it, the form's main button stays the loudest
    button("Panel.Danger.Button.box", (c["panel"], danger, 1), alarm, c["text"])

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
    )

    rest, chosen, hover = c["background"], c["selected"], c["hover"]
    box(
        "Tab.box",
        (rest, rest, 1),
        [
            (("selected", "focus"), (chosen, accent, 2)),
            (("selected",), (chosen, chosen, 1)),
            (("active",), (hover, hover, 1)),
        ],
        SMALL_RADIUS,
    )
    for name, rest, chosen, hover in (
        ("Tool.box", c["background"], c["selected"], c["hover"]),
        ("Sidebar.Tool.box", c["sidebar"], c["row_selected"], c["row_hover"]),
    ):
        box(
            name,
            (rest, rest, 1),
            [
                (("disabled",), (rest, rest, 1)),
                (("selected", "focus"), (chosen, accent, 2)),
                (("selected",), (chosen, chosen, 1)),
                (("pressed",), (chosen, chosen, 1)),
                (("active", "focus"), (hover, accent, 2)),
                (("focus",), (rest, accent, 2)),
                (("active",), (hover, hover, 1)),
            ],
            SMALL_RADIUS,
        )

    rest, chosen, hover = c["sidebar"], c["row_selected"], c["row_hover"]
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
        SMALL_RADIUS,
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


# With a tick in the given colour, the gap to the text is part of the image
def _checkbox(look: Look, tick: str | None = None) -> Image.Image:
    fill, border, line = look
    image = Image.new("RGBA", (CHECK + CHECK_GAP, CHECK), (0, 0, 0, 0))
    image.paste(shapes.rounded(CHECK, CHECK, 5, fill, border, line))

    if tick is not None:
        scale = shapes.SCALE
        sheet = Image.new("RGBA", (image.width * scale, image.height * scale), (0, 0, 0, 0))
        points = [(x * scale, y * scale) for x, y in ((4.8, 9.4), (7.8, 12.4), (13.2, 6.2))]
        ImageDraw.Draw(sheet).line(points, fill=tick, width=2 * scale, joint="curve")
        image.alpha_composite(sheet.resize(image.size, Image.Resampling.BOX))

    return image


# Made in Tcl like the fonts, so an image lives as long as its window without a Python reference
def _image(root: tk.Misc, name: str, image: Image.Image) -> str:
    data = BytesIO()
    image.save(data, "PNG")
    root.tk.call("image", "create", "photo", name, "-data", data.getvalue())
    return name


def _layouts(style: ttk.Style) -> None:
    for surface in SURFACES:
        prefix = "" if surface == "Background" else f"{surface}."
        fill = f"{surface}.fill"

        for kind in ("", "Accent.", "Danger."):
            own = f"{prefix}{kind}Button.box"
            shape = own if own in style.element_names() else f"{kind}Button.box"
            label = _node("Button.padding", _node("Button.label"))
            style.layout(f"{prefix}{kind}TButton", _node(fill, _node(shape, label)))

        text = _node("Entry.padding", _node("Entry.textarea"))
        style.layout(f"{prefix}TEntry", _node(fill, _node("Field.box", text)))

        arrow = ("Field.arrow", {"side": "right", "sticky": ""})
        text = _node("Combobox.padding", _node("Combobox.textarea"))
        style.layout(f"{prefix}TCombobox", _node(fill, _node("Field.box", [arrow, *text])))

    arrow = ("Button.arrow", {"side": "right", "sticky": ""})
    label = _node("Menubutton.padding", _node("Menubutton.label"))
    style.layout("TMenubutton", _node("Background.fill", _node("Button.box", [arrow, *label])))
    label = _node("Toolbutton.padding", _node("Toolbutton.label"))
    style.layout("Toolbutton", _node("Background.fill", _node("Tool.box", label)))
    style.layout("Sidebar.Toolbutton", _node("Sidebar.fill", _node("Sidebar.Tool.box", label)))
    label = _node("Notebook.padding", _node("Notebook.label"))
    style.layout("TNotebook.Tab", _node("Background.fill", _node("Tab.box", label)))

    tick = ("Check.box", {"side": "left", "sticky": ""})
    label = _node("Checkbutton.label")
    style.layout("TCheckbutton", _node("Checkbutton.padding", [tick, *label]))

    for orient in ("Horizontal", "Vertical"):
        style.layout(f"{orient}.TSeparator", _node(f"{orient}.line"))

    style.layout("Favourite.TFrame", _node("Sidebar.fill", _node("Favourite.box")))
    # Covers a whole list row while its name is edited
    text = _node("Entry.padding", _node("Entry.textarea"))
    style.layout("Rename.TEntry", _node("Sidebar.fill", _node("Field.box", text)))


def _node(name: str, children: list[Any] | None = None) -> list[Any]:
    options: dict[str, Any] = {"sticky": "nswe"}

    if children:
        options["children"] = children

    return [(name, options)]


def _styles(style: ttk.Style, c: dict[str, str], linespace: int) -> None:
    _base(style, c)
    _buttons(style, c)
    _fields(style, c, linespace)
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
    style.configure("Small.TLabel", foreground=c["muted"], font=SMALL_FONT)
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
    danger = (c["danger"], c["danger_hover"], c["danger_hover"], idle)
    _filled(style, "Danger.TButton", danger, c["accent_text"], c["disabled"])
    _filled(style, "TMenubutton", secondary, c["button_text"], c["disabled"])
    style.configure("TMenubutton", arrowcolor=c["button_text"], anchor="w", padding=(14, 9, 0, 9))

    flat = [("disabled", c["background"]), ("pressed", c["selected"]), ("active", c["hover"])]
    style.configure(
        "Toolbutton",
        background=c["background"],
        foreground=c["text"],
        bordercolor=c["background"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        focuscolor=c["accent"],
        focusthickness=1,
        relief="flat",
        padding=(10, 5),
        anchor="center",
    )
    style.map(
        "Toolbutton",
        background=[("selected", c["selected"]), *flat],
        lightcolor=[("selected", c["selected"]), *flat],
        darkcolor=[("selected", c["selected"]), *flat],
        bordercolor=[("selected", c["selected"]), *flat],
        relief=[("pressed", "flat"), ("selected", "flat")],
    )

    style.configure(
        "TCheckbutton", background=c["background"], foreground=c["text"], padding=(2, 5)
    )
    style.map("TCheckbutton", background=[("active", c["background"])])
    style.configure(
        "TRadiobutton",
        background=c["background"],
        foreground=c["text"],
        indicatorbackground=c["field"],
        indicatorforeground=c["accent_text"],
        upperbordercolor=c["border"],
        lowerbordercolor=c["border"],
        indicatormargin=(1, 1, 6, 1),
        padding=2,
    )
    style.map(
        "TRadiobutton",
        background=[("active", c["background"])],
        indicatorbackground=[
            ("disabled", c["background"]),
            ("selected", c["accent"]),
            ("pressed", c["selected"]),
        ],
        upperbordercolor=[("focus", c["accent"]), ("selected", c["accent"])],
        lowerbordercolor=[("focus", c["accent"]), ("selected", c["accent"])],
    )


def _fields(style: ttk.Style, c: dict[str, str], linespace: int) -> None:
    border = [("invalid", c["error"]), ("focus", c["accent"])]

    for name in ("TEntry", "TCombobox", "TSpinbox"):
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
    style.configure("TSpinbox", arrowsize=10)
    style.configure("Rename.TEntry", padding=(14, 0))
    style.configure("ComboboxPopdownFrame", relief="solid", borderwidth=1, bordercolor=c["border"])

    style.configure(
        "Treeview",
        background=c["field"],
        fieldbackground=c["field"],
        foreground=c["text"],
        bordercolor=c["border"],
        lightcolor=c["field"],
        darkcolor=c["field"],
        rowheight=linespace + 8,
    )
    style.map(
        "Treeview",
        background=[("disabled", c["background"]), ("selected", c["accent"])],
        foreground=[("disabled", c["disabled"]), ("selected", c["accent_text"])],
        bordercolor=[("focus", c["accent"])],
    )
    style.configure(
        "Heading",
        background=c["background"],
        foreground=c["muted"],
        bordercolor=c["border"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        relief="flat",
        padding=(6, 3),
        font=HEADING_FONT,
    )
    style.map("Heading", background=[("active", c["hover"])])

    style.configure(
        "TProgressbar",
        background=c["accent"],
        troughcolor=c["field"],
        bordercolor=c["field"],
        lightcolor=c["accent"],
        darkcolor=c["accent"],
    )
    style.configure(
        "TScale",
        background=c["button"],
        troughcolor=c["field"],
        bordercolor=c["border"],
        lightcolor=c["button"],
        darkcolor=c["button"],
    )
    style.map("TScale", background=[("active", c["button_hover"])])


def _containers(style: ttk.Style, c: dict[str, str]) -> None:
    style.configure("TFrame", background=c["background"])
    style.configure("TPanedwindow", background=c["background"])
    style.configure("Sash", sashthickness=6, gripcount=0, gripsize=0)
    style.configure(
        "TLabelframe",
        background=c["background"],
        bordercolor=c["border"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        relief="solid",
        borderwidth=1,
        labelmargins=(0, 0, 0, 4),
        labeloutside=True,
    )
    style.configure("TLabelframe.Label", background=c["background"], foreground=c["muted"])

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
        padding=(14, 7),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", c["selected"]), ("active", c["hover"])],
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
    # Fills the inside of the rounded row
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
        ("Rail", ("TFrame", "TLabel", "Muted.TLabel", "Error.TLabel")),
        ("Sidebar", ("TFrame", "TLabel", "Muted.TLabel", "Heading.TLabel", "Toolbutton")),
    ):
        for kind in kinds:
            style.configure(f"{prefix}.{kind}", background=c[prefix.lower()])

    style.configure("Panel.Title.TLabel", foreground=c["heading"], font=TITLE_FONT)
    panel = c["panel"]

    for kind in ("TEntry", "TCombobox"):
        style.configure(f"Panel.{kind}", padding=(12, 13))

    style.configure("Panel.Danger.TButton", background=panel, foreground=c["error"])
    style.map(
        "Panel.Danger.TButton",
        background=[
            ("disabled", c["button_disabled"]),
            ("pressed", c["danger_hover"]),
            ("active", c["danger"]),
        ],
        foreground=[
            ("disabled", c["disabled"]),
            ("pressed", c["accent_text"]),
            ("active", c["accent_text"]),
        ],
    )
    style.configure("Panel.TCheckbutton", background=panel)
    style.map("Panel.TCheckbutton", background=[("active", panel)])


def _options(root: tk.Misc, c: dict[str, str]) -> None:
    # Plain tk widgets: menus, the canvas behind scrolled frames, simpledialog prompts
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
        "*Message.background": c["background"],
        "*Message.foreground": c["text"],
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
        # Not by <<ThemeChanged>>: Aqua sends no event to a frame on a hidden tab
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
