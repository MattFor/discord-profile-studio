import tkinter as tk
from tkinter import font as tkfont, ttk

import pytest

from discord_profile_studio.gui import fonts, theme

pytestmark = pytest.mark.gui

TEXT_ON = [
    *((text, on) for text in ("text", "muted", "error") for on in ("background", "panel", "rail")),
    *((text, on) for text in ("text", "muted", "heading") for on in ("sidebar", "field")),
    *((text, on) for text in ("text", "muted") for on in ("hover", "selected")),
    *(
        (text, on)
        for text in ("text", "muted", "heading")
        for on in ("row_hover", "row_selected", "row_selected_hover")
    ),
    *((text, on) for text in ("heading",) for on in ("background", "panel", "selected")),
    *(("button_text", on) for on in ("button", "button_hover", "button_pressed")),
    *(("accent_text", on) for on in ("accent", "accent_hover", "accent_pressed")),
    *(("accent_text", on) for on in ("danger", "danger_hover")),
    ("text", "menu"),
    ("tooltip_text", "tooltip"),
    *((text, "header") for text in ("text", "muted", "error")),
    *((text, on) for text in ("paint", "link") for on in ("panel", "rail")),
    ("paint", "field"),
    ("muted", "sidebar"),
    ("heading", "row_selected"),
]
SHAPES_ON = [
    ("icon_text", "icon"),
    ("icon_text", "icon_hover"),
    ("paint", "background"),
    ("paint", "menu"),
    ("online", "header"),
    ("online", "background"),
    ("accent_text", "accent"),
    ("problem", "rail"),
    ("accent", "rail"),
    ("accent", "panel"),
    ("error", "field"),
]
PANEL_STYLES = [
    "TFrame",
    "TLabel",
    "Muted.TLabel",
    "Error.TLabel",
    "Title.TLabel",
    "TCheckbutton",
]
SHAPED: dict[str, type[ttk.Entry | ttk.Button]] = {
    "TEntry": ttk.Entry,
    "Panel.TEntry": ttk.Entry,
    "Sidebar.TEntry": ttk.Entry,
    "TCombobox": ttk.Combobox,
    "Panel.TCombobox": ttk.Combobox,
    "TButton": ttk.Button,
    "Accent.TButton": ttk.Button,
    "Panel.TButton": ttk.Button,
    "Panel.Accent.TButton": ttk.Button,
    "Panel.Danger.TButton": ttk.Button,
}


def luminance(colour: str) -> float:
    channels = [int(colour[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("name", theme.THEMES)
@pytest.mark.parametrize(("text", "surface"), TEXT_ON)
def test_text_is_readable_on_its_surface(name: str, text: str, surface: str):
    colours = theme.palette(name)

    assert contrast(colours[text], colours[surface]) >= 4.5


@pytest.mark.parametrize("name", theme.THEMES)
@pytest.mark.parametrize(("shape", "surface"), SHAPES_ON)
def test_icons_and_marks_stand_out_from_their_surface(name: str, shape: str, surface: str):
    colours = theme.palette(name)

    assert contrast(colours[shape], colours[surface]) >= 3


def test_both_palettes_name_the_same_colours():
    assert theme.THEMES == ("dark", "light")
    assert theme.palette("dark").keys() == theme.palette("light").keys()


def test_an_unknown_theme_falls_back_to_the_default():
    assert theme.resolve("purple") == theme.DEFAULT
    assert theme.palette("purple") == theme.palette(theme.DEFAULT)


@pytest.mark.parametrize("name", theme.THEMES)
def test_apply_uses_the_palette_on_clam(root: tk.Tk, name: str):
    assert theme.apply(root, name) == name

    style = ttk.Style(root)
    colours = theme.palette(name)
    assert theme.current(root) == name
    assert style.theme_use() == f"dps-{name}"
    assert style.lookup("TFrame", "background") == colours["background"]
    assert style.lookup("TEntry", "fieldbackground") == colours["field"]
    assert style.lookup("Muted.TLabel", "foreground") == colours["muted"]
    assert style.lookup("Error.TLabel", "foreground") == colours["error"]
    assert style.lookup("Panel.Danger.TButton", "foreground") == colours["error"]
    assert style.lookup("Accent.TButton", "background") == colours["accent"]
    assert str(style.lookup("Heading.TLabel", "font")) == theme.HEADING_FONT


def test_every_button_state_has_a_colour(root: tk.Tk):
    theme.apply(root, "dark")
    style = ttk.Style(root)
    colours = theme.palette("dark")

    assert style.lookup("TButton", "background", ["disabled"]) == colours["button_disabled"]
    assert style.lookup("TButton", "background", ["active"]) == colours["button_hover"]
    assert style.lookup("TButton", "background", ["pressed"]) == colours["button_pressed"]
    assert style.lookup("TButton", "foreground", ["disabled"]) == colours["disabled"]


def test_switching_restyles_plain_tk_widgets_made_earlier(root: tk.Tk):
    theme.apply(root, "dark")
    menu = tk.Menu(root)
    window = tk.Toplevel(root)

    theme.apply(root, "light")
    root.update_idletasks()

    light = theme.palette("light")
    assert str(menu.cget("background")) == light["menu"]
    assert str(window.cget("background")) == light["background"]
    assert str(root.cget("background")) == light["background"]


def test_switching_recolours_the_list_of_a_combobox_made_earlier(root: tk.Tk):
    theme.apply(root, "dark")
    combo = ttk.Combobox(root)

    theme.apply(root, "light")

    listbox = f"{root.tk.call('ttk::combobox::PopdownWindow', combo)}.f.l"

    if not int(root.tk.call("winfo", "exists", listbox)):
        pytest.skip("Aqua on Tk 9 lists the values in a native menu")

    assert str(root.tk.call(listbox, "cget", "-background")) == theme.palette("light")["field"]


def test_a_combobox_list_without_a_listbox_does_not_stop_a_switch(root: tk.Tk):
    # The popdown Aqua builds on Tk 9: a native menu, no Listbox
    root.tk.eval("""
        proc ttk::combobox::PopdownWindow {cb} {
            if {![winfo exists $cb.popdown]} { toplevel $cb.popdown; menu $cb.popdown.menu }
            return $cb.popdown
        }
    """)
    ttk.Combobox(root)

    assert theme.apply(root, "light") == "light"


def test_plain_tk_widgets_made_later_follow_the_option_database(root: tk.Tk):
    theme.apply(root, "light")

    window = tk.Toplevel(root)
    entry = tk.Entry(window)

    light = theme.palette("light")
    assert str(window.cget("background")) == light["background"]
    assert str(entry.cget("background")) == light["field"]
    assert str(entry.cget("foreground")) == light["text"]


def test_the_theme_fonts_follow_the_default_font_and_survive_collection(root: tk.Tk):
    theme.apply(root, "dark")

    default = tkfont.nametofont("TkDefaultFont", root=root)
    heading = tkfont.nametofont(theme.HEADING_FONT, root=root)
    assert heading.cget("size") == default.cget("size")
    assert str(heading.cget("family")).startswith(str(default.cget("family")))
    assert heading.cget("weight") == "bold" or heading.cget("family") == fonts.STRONG
    assert theme.SMALL_FONT in tkfont.names(root)


def test_applying_twice_is_harmless(root: tk.Tk):
    theme.apply(root, "dark")
    theme.apply(root, "light")

    assert theme.apply(root, "dark") == "dark"
    assert ttk.Style(root).lookup("TFrame", "background") == theme.palette("dark")["background"]


@pytest.mark.parametrize("name", theme.THEMES)
def test_styles_named_after_a_surface_use_its_colour(root: tk.Tk, name: str):
    theme.apply(root, name)
    style = ttk.Style(root)
    colours = theme.palette(name)

    for kind in PANEL_STYLES:
        assert style.lookup(f"Panel.{kind}", "background") == colours["panel"]

    for kind in ("TFrame", "Muted.TLabel", "Heading.TLabel", "Toolbutton"):
        assert style.lookup(f"Sidebar.{kind}", "background") == colours["sidebar"]

    assert style.lookup("Rail.TFrame", "background") == colours["rail"]
    assert style.lookup("Panel.Muted.TLabel", "foreground") == colours["muted"]
    assert str(style.lookup("Panel.Title.TLabel", "font")) == theme.TITLE_FONT


@pytest.mark.parametrize("name", SHAPED)
def test_controls_are_drawn_on_the_surface_they_are_named_after(root: tk.Tk, name: str):
    theme.apply(root, "dark")
    style = ttk.Style(root)
    first = name.partition(".")[0]
    surface = first if first in theme.SURFACES else "Background"

    shape = style.layout(name)[0][0]
    assert shape.startswith(f"{surface}.")
    assert shape in style.element_names()
    assert SHAPED[name](root, style=name).winfo_reqheight() >= 2 * theme.CUT


@pytest.mark.parametrize(
    ("prefix", "surface"), [("", "background"), ("Panel.", "panel"), ("Sidebar.", "sidebar")]
)
def test_an_idle_scrollbar_disappears_into_its_surface(root: tk.Tk, prefix: str, surface: str):
    theme.apply(root, "dark")
    style = ttk.Style(root)
    colours = theme.palette("dark")
    busy, idle = f"{prefix}Vertical.TScrollbar", f"{prefix}Idle.Vertical.TScrollbar"

    assert style.lookup(busy, "troughcolor") == colours[surface]
    assert style.lookup(busy, "background") == colours["scrollbar"]
    assert style.lookup(busy, "background", ["active"]) == colours["scrollbar_hover"]

    for state in ([], ["active"], ["pressed"]):
        assert style.lookup(idle, "background", state) == colours[surface]


@pytest.mark.parametrize("name", ["TCheckbutton", "Panel.TCheckbutton"])
def test_a_checkbox_is_drawn_and_leaves_room_before_its_text(root: tk.Tk, name: str):
    theme.apply(root, "dark")

    empty = ttk.Checkbutton(root, style=name)

    assert "Check.box" in str(ttk.Style(root).layout(name))
    assert empty.winfo_reqwidth() >= theme.CHECK + theme.CHECK_GAP


def test_a_rename_entry_is_a_plate_on_the_sidebar_and_fits_a_row(root: tk.Tk):
    theme.apply(root, "dark")

    rename = ttk.Entry(root, style="Rename.TEntry")
    layout = str(ttk.Style(root).layout("Rename.TEntry"))
    assert "Sidebar.Field.box" in layout
    assert rename.winfo_reqheight() < ttk.Entry(root).winfo_reqheight()


def test_the_images_belong_to_their_window(root: tk.Tk):
    theme.apply(root, "dark")
    other = tk.Tk()
    other.withdraw()
    theme.apply(other, "dark")
    other.destroy()

    assert "dps-dark-Panel.Field.box" in root.image_names()
    theme.apply(root, "light")
    theme.apply(root, "dark")
    assert ttk.Button(root, text="Save").winfo_reqheight() >= 2 * theme.CUT


def test_preparing_a_theme_changes_nothing_on_screen(root: tk.Tk):
    theme.apply(root, "dark")
    root.update_idletasks()
    sent: list[str] = []
    root.bind("<<ThemeChanged>>", lambda _: sent.append("changed"))

    theme.prepare(root, "light")
    root.update_idletasks()

    assert sent == []
    assert theme.current(root) == "dark"
    assert "dps-light-Panel.Field.box" in root.image_names()


def test_a_switch_reaches_every_widget_once_and_the_visible_ones_first(root: tk.Tk):
    root.deiconify()
    theme.apply(root, "dark")
    tabs = ttk.Notebook(root)
    tabs.pack()
    closed, opened = ttk.Frame(tabs), ttk.Frame(tabs)
    tabs.add(opened)
    tabs.add(closed)
    inner = ttk.Label(opened, text="Open")
    inner.pack()
    root.update()
    sent: list[tk.Misc] = []

    for widget in (closed, opened, inner):
        widget.bind("<<ThemeChanged>>", lambda _, widget=widget: sent.append(widget))

    theme.apply(root, "light")
    root.update()

    assert sent == [opened, inner, closed]


def test_a_widget_destroyed_during_a_switch_does_not_stop_it(root: tk.Tk):
    theme.apply(root, "dark")
    first, second = ttk.Frame(root), ttk.Frame(root)
    root.update_idletasks()
    sent: list[str] = []
    first.bind("<<ThemeChanged>>", lambda _: second.destroy())
    root.bind("<<ThemeChanged>>", lambda _: sent.append("root"))

    theme.apply(root, "light")
    root.update_idletasks()

    assert sent
    assert not second.winfo_exists()


ACCENTS = ["#000000", "#ffffff", "#1a1b1f", "#eceef2", "#808080", "#ffcc00", "#ff0000", "#00ff00"]


# Whatever colour is picked, a button can be read and a focus ring can be seen
@pytest.mark.parametrize("name", theme.THEMES)
@pytest.mark.parametrize("accent", [*ACCENTS, "#0000ff", "#5865f3", "#25272e", "#00ffff"])
def test_any_accent_stays_readable_and_visible(name: str, accent: str):
    colours = theme.palette(name, accent)

    for surface in ("background", "panel", "field"):
        assert contrast(colours["accent"], colours[surface]) >= 3

    for state in ("accent", "accent_hover", "accent_pressed"):
        assert contrast(colours["accent_text"], colours[state]) >= 4.5


@pytest.mark.parametrize("name", theme.THEMES)
def test_an_accent_that_already_stands_out_is_used_as_chosen(name: str):
    assert theme.palette(name, "#D9480F")["accent"] == "#d9480f"


@pytest.mark.parametrize("accent", ["", "  ", "#5865F2", "purple", "#12"])
def test_no_accent_the_default_one_or_a_wrong_one_leaves_the_theme_as_it_is(accent: str):
    assert theme.palette("dark", accent) == theme.palette("dark")


@pytest.mark.gui
def test_an_accent_restyles_the_open_window_and_goes_again(root: tk.Tk):
    theme.apply(root, "dark", "#ea580c")
    style = ttk.Style(root)

    assert theme.in_use(root) == ("dark", "#ea580c")
    assert theme.colours(root)["accent"] == "#ea580c"
    assert str(style.lookup("TEntry", "selectbackground")) == "#ea580c"

    theme.apply(root, "light", theme.accent(root))

    assert theme.in_use(root) == ("light", "#ea580c")

    theme.apply(root, "light")

    assert theme.in_use(root) == ("light", "")
    assert str(style.lookup("TEntry", "selectbackground")) == theme.LIGHT["accent"]
