import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from PIL import Image, ImageTk

from discord_profile_studio.core.paths import cache_dir
from discord_profile_studio.gui import shapes, theme
from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.gui.preview.presence_card import PresenceCard
from discord_profile_studio.gui.preview.renderer import MUTED, Ink, Renderer
from discord_profile_studio.gui.preview.widget_card import BODY, WIDTH, WidgetCard
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models.favourite import Favourite

MARGIN = 16
# Pixels per wheel notch
SCROLL_STEP = 24
# Between the dots of the drawing board, and where a dot is in its square
GRID_STEP = 16
GRID_DOT = (7, 7)
GRID = "drawing-board"
EMPTY = "This favourite has no widgets"
EMPTY_INK = Ink(MUTED, BODY)


class PreviewPanel(ttk.Frame):
    canvas: tk.Canvas
    scrollbar: ttk.Scrollbar
    grid_image: ImageTk.PhotoImage
    images: ImageStore
    presence: PresenceCard
    empty: Renderer

    def __init__(self, master: tk.Misc, state: AppState) -> None:
        super().__init__(master)
        self.state_store: AppState = state
        self.cards: list[WidgetCard] = []
        # The editor tab that is open, it decides which part the preview scrolls to
        self.section: Section = Section.RPC
        # Index of the widget open in the editor, and whether its card still has to scroll into view
        self.selected: int | None = None
        self.unseen: bool = False
        # Where the widget cards start, below the presence card
        self.widgets_top: int = MARGIN
        # Of what was drawn, and of the canvas when it was drawn
        self.height: int = 0
        self.width: int = 0
        self.grid_drawn: tuple[str, int, int] | None = None
        # Tk rounds the view to whole scroll steps: where a redraw aimed it, and where it landed
        self.aimed: float = 0
        self.landed: float | None = None

    def build(self) -> None:
        self.scrollbar = ttk.Scrollbar(self, orient="vertical")
        self.canvas = tk.Canvas(
            self,
            width=WIDTH + 2 * MARGIN,
            highlightthickness=0,
            yscrollcommand=self._scrolled,
            yscrollincrement=SCROLL_STEP,
        )
        self.scrollbar.configure(command=self.canvas.yview)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.grid_image = ImageTk.PhotoImage("RGB", (1, 1), master=self)
        self.canvas.create_image(0, 0, image=self.grid_image, anchor="nw", tags=GRID)
        self.empty = Renderer(self.canvas, "widgets-empty")
        self.images = ImageStore(
            cache_dir(), self, lambda: self.refresh(self.state_store.previewed)
        )
        self.presence = PresenceCard(self.canvas, self.images)

        # Bound on the canvas, not on all, so the editor's scrolled list never unbinds it
        self.canvas.bind("<MouseWheel>", self._wheel)

        if str(self.tk.call("tk", "windowingsystem")) == "x11":
            self.canvas.bind("<Button-4>", lambda _: self._scroll(-1))
            self.canvas.bind("<Button-5>", lambda _: self._scroll(1))

        self.canvas.bind("<Configure>", self._resized)
        unsubscribe = self.state_store.subscribe(self.refresh)
        self.bind("<<ThemeChanged>>", lambda _: self._recolour())
        # Aqua sends no theme event to a preview hidden behind an aside
        self.bind("<Map>", lambda _: self._recolour())
        self.bind("<Destroy>", lambda _: self._closed(unsubscribe))
        self._recolour()
        self.refresh(self.state_store.previewed)

    def show(self, section: Section) -> None:
        self.section = section
        self.landed = None
        top = self.widgets_top - MARGIN if section is Section.WIDGETS else 0
        self.canvas.yview_moveto(top / self.height if self.height else 0)
        self.unseen = True
        self._outline()
        self._reveal()

    # The card may not be drawn yet, a later redraw then outlines it and scrolls to it
    def select_widget(self, index: int | None) -> None:
        self.selected = index
        self.unseen = True
        self._outline()
        self._reveal()

    def refresh(self, favourite: Favourite) -> None:
        top = self.canvas.canvasy(0)
        self.images.wanted.clear()
        self.presence.clear()
        self.empty.clear()

        for card in self.cards:
            card.clear()

        # Cards are reused because Tk never frees a canvas tag name
        self.cards += [
            WidgetCard(self.canvas, self.images) for _ in favourite.widgets[len(self.cards) :]
        ]
        # Centred once the pane is dragged wider than a card
        x = max(MARGIN, (self.canvas.winfo_width() - WIDTH) // 2)
        y = MARGIN
        y += self.presence.draw(favourite.presence, x, y, int(time.time())) + MARGIN
        moved = y - self.widgets_top
        self.widgets_top = y

        if not favourite.widgets:
            y = self.empty.text((x, y), EMPTY, EMPTY_INK, WIDTH) + MARGIN

        for card, widget in zip(self.cards, favourite.widgets, strict=False):
            y += card.draw(widget, x, y) + MARGIN

        self.images.prune()
        self.height = y
        self.canvas.configure(scrollregion=(0, 0, x + WIDTH + MARGIN, y))
        self._draw_grid()

        # Any other redraw keeps the place the user scrolled to
        if moved and self.section is Section.WIDGETS:
            self._follow(top, moved)

        self._outline()
        self._reveal()

    # A hovered favourite is not the one in the editor, so none of its cards is selected
    def _editing(self) -> bool:
        return self.state_store.previewed is self.state_store.current

    def _outline(self) -> None:
        editing = self.section is Section.WIDGETS and self._editing()

        for index, card in enumerate(self.cards):
            card.outline(shown=editing and index == self.selected)

    # Once per selection, so typing never scrolls, and never while another tab is open
    def _reveal(self) -> None:
        if not self.unseen or self.section is not Section.WIDGETS or not self._editing():
            return

        for index, card in enumerate(self.cards):
            box = self.canvas.bbox(card.tag) if index == self.selected else None

            if box:
                self.unseen = False
                self._scroll_to(box[1], box[3])

    def _scroll_to(self, first: int, last: int) -> None:
        top, view = self.canvas.canvasy(0), self.canvas.winfo_height()

        if first >= top and last <= top + view:
            return

        start = first - MARGIN

        # From below only as far as needed, but a card taller than the view shows its top
        if first >= top:
            start = min(start, last + MARGIN - view)

        self.landed = None
        self.canvas.yview_moveto(start / self.height)

    # The widgets in view stay put when the presence card above them changes height
    def _follow(self, top: float, moved: int) -> None:
        # Carrying the rounding over, hovering a favourite and back lands where it started
        self.aimed = (self.aimed if top == self.landed else top) + moved
        self.canvas.yview_moveto(self.aimed / self.height)
        self.landed = self.canvas.canvasy(0)

    def _recolour(self) -> None:
        self.canvas.configure(background=theme.colours(self)["background"])
        self._draw_grid()

    # The cards lie on a drawing board, whose dots scroll with them
    def _draw_grid(self) -> None:
        # Past the last card, the view can be rounded up to a whole scroll step
        height = max(self.height, self.canvas.winfo_height()) + SCROLL_STEP
        wanted = (theme.current(self), self.canvas.winfo_width(), height)

        if wanted == self.grid_drawn:
            return

        self.grid_drawn = wanted
        colours = theme.colours(self)
        size = wanted[1:]
        dot = Image.new("RGB", (GRID_STEP, GRID_STEP), colours["background"])
        dot.paste(colours["grid"], (*GRID_DOT, GRID_DOT[0] + 2, GRID_DOT[1] + 2))
        sheet = shapes.tiled(dot, *size)
        self.grid_image = ImageTk.PhotoImage(sheet, master=self)
        self.canvas.itemconfigure(GRID, image=self.grid_image)

    def retry_names(self) -> None:
        self.images.retry_names()
        self.refresh(self.state_store.previewed)

    # Hidden by colour like the editor's, so the cards never move when the preview starts to fit
    # Tk passes strings, the stubs say floats
    def _scrolled(self, first: float | str, last: float | str) -> None:
        self.scrollbar.set(first, last)
        idle = float(first) <= 0 and float(last) >= 1
        self.scrollbar.configure(
            style="Idle.Vertical.TScrollbar" if idle else "Vertical.TScrollbar"
        )

    def _resized(self, event: "tk.Event[tk.Canvas]") -> None:
        if event.width != self.width:
            self.width = event.width
            self.refresh(self.state_store.previewed)
        else:
            self._draw_grid()

    def _scroll(self, step: int) -> str:
        self.canvas.yview_scroll(step, "units")
        return "break"

    def _wheel(self, event: "tk.Event[tk.Canvas]") -> str:
        if event.delta:
            return self._scroll(-1 if event.delta > 0 else 1)

        return "break"

    def _closed(self, unsubscribe: Callable[[], None]) -> None:
        unsubscribe()
        self.images.close()
