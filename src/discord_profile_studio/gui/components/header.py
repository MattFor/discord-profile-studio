import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont, ttk

from PIL import Image, ImageTk

from discord_profile_studio.assets import ICON_SMALL
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.components import icons
from discord_profile_studio.gui.components.tooltip import Tooltip
from discord_profile_studio.gui.favourites.item import shorten

LOGO = 20
# Of a menu entry on X11: the room for its tick, which also sets its height
TICK = (26, 26)
TICK_SIZE = 14
TICKED = {"checkbutton", "radiobutton"}
CHEVRON = (18, 12)
NAME_WIDTH = 260
UNSAVED = tr("Unsaved changes")


# The strip at the top: the menus, and the open favourite with a list to open another one. macOS
# keeps its own menu bar, so only the favourite is here
class Header(ttk.Frame):
    switcher: tk.Menubutton | ttk.Menubutton
    tick: ImageTk.PhotoImage
    blank: ImageTk.PhotoImage
    wide: ImageTk.PhotoImage
    chevron: ImageTk.PhotoImage

    # The menus go to the menu bar where the system has one
    def __init__(self, master: tk.Misc, menubar: tk.Menu | None) -> None:
        super().__init__(master, style="Header.TFrame", padding=(12, 0, 8, 0))
        self.menubar = menubar
        self.menus: dict[str, tk.Menu] = {}
        self.buttons: list[tk.Menubutton] = []
        self.x11 = str(self.tk.call("tk", "windowingsystem")) == "x11"

    def build(self, list_favourites: Callable[[tk.Menu], None]) -> None:
        logo = Image.open(ICON_SMALL).resize((LOGO, LOGO), Image.Resampling.LANCZOS)
        self.logo = ImageTk.PhotoImage(logo, master=self)
        ttk.Label(self, image=self.logo, style="Header.TLabel").pack(side="left", padx=(0, 8))
        self.tick = ImageTk.PhotoImage("RGBA", TICK, master=self)
        # An image that nothing was drawn on has no size in Tk
        self.blank = ImageTk.PhotoImage(Image.new("RGBA", TICK), master=self)
        self.wide = ImageTk.PhotoImage(Image.new("RGBA", (TICK[0] + 6, TICK[1])), master=self)
        self.chevron = ImageTk.PhotoImage("RGBA", CHEVRON, master=self)

        if self.menubar is None:
            self.switcher = self._button("")
            self.switcher.configure(font=theme.HEADING_FONT)
        else:
            self.switcher = ttk.Menubutton(self, style="Header.TMenubutton", takefocus=False)

        self.switcher.pack(side="right")
        self.switcher.configure(image=self.chevron, compound="right")
        names = tk.Menu(self.switcher, tearoff=False)
        names.configure(postcommand=lambda: list_favourites(names))
        self.switcher.configure(menu=names)
        Tooltip(self.switcher, tr("Open another favourite"))
        self.unsaved = ttk.Label(self, style="Header.TLabel", font=theme.SMALL_FONT)
        self.unsaved.pack(side="right")

        self.bind("<<ThemeChanged>>", lambda _: self._recolour())

    # Once all menus are there, a theme change calls it again
    def finish(self) -> None:
        for menu in self.menus.values():
            self.dress(menu)

        # F10 opens the first one
        self.switcher.lift()
        self._recolour()

    def show(self, name: str, *, dirty: bool) -> None:
        font = tkfont.nametofont(theme.HEADING_FONT, root=self)
        self.switcher.configure(text=shorten(name, font, NAME_WIDTH))
        self.unsaved.configure(text=UNSAVED if dirty else "")

    def _button(self, label: str) -> tk.Menubutton:
        button = tk.Menubutton(
            self,
            text=label,
            underline=0 if label else -1,
            font="TkMenuFont",
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            takefocus=0,
        )
        self.buttons.append(button)

        if self.x11:
            button.bind("<Motion>", self._slide)

        return button

    # An open menu follows the pointer to the next name, as in a menu bar
    def _slide(self, event: "tk.Event[tk.Misc]") -> None:
        opened = str(self.tk.globalgetvar("::tk::Priv(postedMb)"))
        over = self.winfo_containing(event.x_root, event.y_root)

        if opened and over in self.buttons and str(over) != opened:
            self.tk.call("tk::MbPost", over)

    # Tk opens a submenu under the pointer only below a menu bar of its own, or with this mark
    def _follow(self, _: "tk.Event[tk.Misc]") -> None:
        self.tk.globalsetvar("::tk::Priv(menuActivated)", 1)

    # name is the one that macOS knows a menu of its own by
    def menu(self, label: str, name: str = "") -> tk.Menu:
        if self.menubar is not None:
            menu = tk.Menu(self.menubar, tearoff=False, name=name or label.lower())
            self.menubar.add_cascade(label=label, menu=menu)
        else:
            button = self._button(label)
            button.pack(side="left")
            menu = tk.Menu(button, tearoff=False)
            button.configure(menu=menu)
            menu.bind("<Map>", self._follow)

        self.menus[label] = menu
        return menu

    # Tk draws a bright line on a dark menu on X11, a gap that nothing can choose parts groups there
    def rule(self, menu: tk.Menu) -> None:
        if self.x11:
            menu.add_command(state="disabled", font=("TkDefaultFont", 1))
        else:
            menu.add_separator()

    # X11 leaves menus to the program: taller rows, and the studio's own tick for a chosen entry
    def dress(self, menu: tk.Menu) -> None:
        last = menu.index("end")

        if not self.x11 or last is None:
            return

        kinds = [menu.type(index) for index in range(last + 1)]
        # Tk moves the entries with a tick a little to the right
        plain = self.wide if set(kinds) & TICKED else self.blank

        for index, kind in enumerate(kinds):
            if not menu.entrycget(index, "label"):
                continue

            menu.entryconfigure(index, image=plain, compound="left")

            if kind in TICKED:
                menu.entryconfigure(
                    index, image=self.blank, selectimage=self.tick, indicatoron=False
                )
            elif kind == "cascade" and (below := str(menu.entrycget(index, "menu"))):
                self.dress(menu.nametowidget(below))

    def _recolour(self) -> None:
        c = theme.colours(self)

        for button in self.buttons:
            button.configure(
                background=c["header"],
                foreground=c["text"],
                activebackground=c["row_selected"],
                activeforeground=c["heading"],
            )

        sheet = Image.new("RGBA", TICK, (0, 0, 0, 0))
        mark = icons.draw(icons.TICK, TICK_SIZE, c["paint"])
        sheet.paste(mark, ((TICK[0] - TICK_SIZE) // 2 - 2, (TICK[1] - TICK_SIZE) // 2))
        # In place, so the menus need no new image
        self.tick.paste(sheet)
        self.chevron.paste(shapes.chevron(*CHEVRON, c["muted"]))
