import tkinter as tk
from tkinter import font as tkfont, ttk

import pytest

from discord_profile_studio.gui import theme

pytestmark = pytest.mark.gui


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
    assert style.lookup("Danger.TButton", "background") == colours["danger"]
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
    assert heading.cget("family") == default.cget("family")
    assert heading.cget("weight") == "bold"
    assert theme.SMALL_FONT in tkfont.names(root)


def test_applying_twice_is_harmless(root: tk.Tk):
    theme.apply(root, "dark")
    theme.apply(root, "light")

    assert theme.apply(root, "dark") == "dark"
    assert ttk.Style(root).lookup("TFrame", "background") == theme.palette("dark")["background"]
