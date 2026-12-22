import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Final

from discord_profile_studio.core.logging import get
from discord_profile_studio.gui.components.scrollable import ScrollableFrame

# Every platform ships clam, and its elements take colours where the native ones ignore them
BASE: Final[str] = "clam"
DEFAULT: Final[str] = "dark"

HEADING_FONT: Final[str] = "DpsHeadingFont"
SMALL_FONT: Final[str] = "DpsSmallFont"

# Close to Discord's own greys, blurple is the one accent
DARK: Final[dict[str, str]] = {
    "background": "#2b2d31",
    "field": "#1e1f22",
    "border": "#3f4147",
    "text": "#dbdee1",
    "muted": "#949ba4",
    "heading": "#f2f3f5",
    "disabled": "#6d6f78",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "button": "#4e5058",
    "button_hover": "#5c5e66",
    "button_pressed": "#6d6f78",
    "button_text": "#ffffff",
    "button_disabled": "#3d3f45",
    "hover": "#35373c",
    "selected": "#404249",
    "selected_hover": "#46484f",
    "danger": "#da373c",
    "danger_hover": "#a12828",
    "error": "#fa777c",
    "scrollbar": "#1a1b1e",
    "scrollbar_hover": "#121315",
    "menu": "#111214",
    "tooltip": "#111214",
    "tooltip_text": "#dbdee1",
}

LIGHT: Final[dict[str, str]] = {
    "background": "#f2f3f5",
    "field": "#ffffff",
    "border": "#c4c9ce",
    "text": "#313338",
    "muted": "#5c5e66",
    "heading": "#060607",
    "disabled": "#a0a3aa",
    "accent": "#5865f2",
    "accent_hover": "#4752c4",
    "accent_pressed": "#3c45a5",
    "accent_text": "#ffffff",
    "button": "#e3e5e8",
    "button_hover": "#d7d9dc",
    "button_pressed": "#c4c9ce",
    "button_text": "#313338",
    "button_disabled": "#e9eaec",
    "hover": "#e3e5e8",
    "selected": "#d4d7dc",
    "selected_hover": "#ccd0d5",
    "danger": "#da373c",
    "danger_hover": "#a12828",
    "error": "#c42b2f",
    "scrollbar": "#c4c9ce",
    "scrollbar_hover": "#a8adb3",
    "menu": "#ffffff",
    "tooltip": "#111214",
    "tooltip_text": "#dbdee1",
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

    if theme not in style.theme_names():
        style.theme_create(theme, parent=BASE)

    style.theme_use(theme)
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


def _font(root: tk.Misc, name: str, family: str, size: int, weight: str) -> None:
    # Made in Tcl, a tkinter Font object would delete the font once it is garbage collected
    action = "configure" if name in tkfont.names(root) else "create"
    root.tk.call("font", action, name, "-family", family, "-size", size, "-weight", weight)


def _styles(style: ttk.Style, c: dict[str, str], linespace: int) -> None:
    _base(style, c)
    _buttons(style, c)
    _fields(style, c, linespace)
    _containers(style, c)
    _favourites(style, c)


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
    style.configure("Placeholder.TLabel", background=c["field"], foreground=c["muted"])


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
        padding=(12, 4),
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
    style.configure("TMenubutton", arrowcolor=c["button_text"], anchor="w")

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
        padding=(8, 3),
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

    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(
            name,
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
            name,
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
    border = [("invalid", c["danger"]), ("focus", c["accent"])]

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
            padding=(6, 4),
        )
        style.map(
            name,
            bordercolor=border,
            lightcolor=[("invalid", c["danger"]), ("focus", c["accent"])],
            fieldbackground=[("disabled", c["background"])],
            foreground=[("disabled", c["disabled"])],
            arrowcolor=[("disabled", c["disabled"]), ("active", c["text"])],
            background=[("active", c["hover"]), ("pressed", c["hover"])],
        )

    # A focused read-only combobox would otherwise paint its whole field in the accent
    style.map(
        "TCombobox",
        fieldbackground=[("disabled", c["background"]), ("readonly", c["field"])],
        selectbackground=[("readonly", "!focus", c["field"])],
        selectforeground=[("readonly", "!focus", c["text"])],
    )
    style.configure("TSpinbox", arrowsize=10)
    style.configure("Rename.TEntry", padding=(4, 0))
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
    style.configure("Sash", sashthickness=6, gripcount=0)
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
        bordercolor=c["border"],
        lightcolor=c["background"],
        darkcolor=c["background"],
        tabmargins=(0, 0, 0, 0),
    )
    style.configure(
        "TNotebook.Tab",
        background=c["field"],
        foreground=c["muted"],
        bordercolor=c["border"],
        lightcolor=c["field"],
        darkcolor=c["field"],
        padding=(12, 4),
        focuscolor=c["background"],
    )
    tab = [("selected", c["background"]), ("active", c["hover"])]
    style.map(
        "TNotebook.Tab",
        background=tab,
        lightcolor=tab,
        darkcolor=tab,
        foreground=[("selected", c["heading"]), ("active", c["text"])],
        padding=[("selected", (12, 6, 12, 4))],
        focuscolor=[("focus", "selected", c["accent"])],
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
    )
    style.map("TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)
    # A scrollbar with nothing to scroll keeps its room but shows no thumb
    flat = c["background"]
    style.configure("Idle.Vertical.TScrollbar", background=flat, lightcolor=flat, darkcolor=flat)
    style.map("Idle.Vertical.TScrollbar", background=[], lightcolor=[], darkcolor=[])


def _favourites(style: ttk.Style, c: dict[str, str]) -> None:
    # selected marks the loaded favourite, active the row under the pointer or the keyboard
    row = [
        ("selected", "active", c["selected_hover"]),
        ("selected", c["selected"]),
        ("active", c["hover"]),
    ]
    style.configure("Favourite.TFrame", background=c["background"])
    style.map("Favourite.TFrame", background=row)
    style.configure("Favourite.TLabel", background=c["background"], foreground=c["text"])
    style.map(
        "Favourite.TLabel",
        background=row,
        foreground=[("selected", c["heading"])],
    )
    style.configure(
        "FavouriteTags.TLabel",
        background=c["background"],
        foreground=c["muted"],
        font=SMALL_FONT,
    )
    style.map("FavouriteTags.TLabel", background=row)
    # The bar at the row's left edge: accent while loaded, the focus colour on the cursor row
    style.configure("FavouriteMarker.TFrame", background=c["background"])
    style.map(
        "FavouriteMarker.TFrame",
        background=[("selected", c["accent"]), ("focus", c["muted"]), *row],
    )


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
