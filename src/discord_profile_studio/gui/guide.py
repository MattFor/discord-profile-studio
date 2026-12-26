import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont, ttk

from discord_profile_studio.assets import GUIDE
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import theme
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.markdown import Block, Span, parse, plain, slug
from discord_profile_studio.system.launcher import TITLE

SIZE = (980, 700)
MIN_SIZE = (680, 420)
TOPICS_WIDTH = 248
MARGIN = 32
INDENT = 22
# Between the columns of a table, and around its rows
GUTTER = 24
CELL = 12
BULLET = "\N{BULLET}"
# Headings the list of topics shows: the ones of a section, and those below it
SECTION, TOPIC = 2, 3


# The user guide in a window of its own, so it can stay open beside the studio
class Guide(tk.Toplevel):
    topics: ScrollableFrame
    text: tk.Text
    scrollbar: ttk.Scrollbar

    def __init__(self, master: tk.Tk, browse: Callable[[str], None]) -> None:
        super().__init__(master)
        self.owner = master
        self.browse = browse
        self.withdraw()
        self.title(tr("User guide - {TITLE}", TITLE=TITLE))
        self.minsize(*MIN_SIZE)
        self.buttons: dict[str, ttk.Button] = {}
        self.tables: list[str] = []

    def build(self) -> None:
        self.topics = ScrollableFrame(self, surface="Sidebar")
        self.topics.build()
        self.topics.canvas.configure(width=TOPICS_WIDTH)
        self.topics.pack(side="left", fill="y")
        self.topics.inner.configure(padding=(8, 14))

        self.scrollbar = ttk.Scrollbar(self, orient="vertical", style="Panel.Vertical.TScrollbar")
        self.text = tk.Text(
            self,
            wrap="word",
            font="TkDefaultFont",
            borderwidth=0,
            highlightthickness=0,
            padx=MARGIN,
            pady=20,
            cursor="arrow",
            yscrollcommand=self._scrolled,
        )
        self.scrollbar.configure(command=self.text.yview)
        self.scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self._write(parse(GUIDE.read_text(encoding="utf-8")))
        self._recolour()
        self._bind_keys()
        self.bind("<<ThemeChanged>>", lambda e: self._recolour() if e.widget is self else None)

    def reveal(self) -> None:
        if not self.winfo_ismapped():
            x, y = self.owner.winfo_rootx() + 40, self.owner.winfo_rooty() + 20
            self.geometry("{}x{}+{}+{}".format(*SIZE, x, y))

        self.deiconify()
        self.lift()
        self.text.focus_set()

    # Where a link or the list of topics points
    def show(self, topic: str) -> None:
        if topic in self.text.mark_names():
            self.text.yview(topic)

    def _bind_keys(self) -> None:
        self.bind("<Escape>", lambda _: self.destroy())
        text = self.text
        # Text that cannot be edited still has a cursor, the keys must move the page instead
        text.bind("<Up>", lambda _: self._scroll(-1))
        text.bind("<Down>", lambda _: self._scroll(1))
        text.bind("<Home>", lambda _: text.yview_moveto(0) or "break")
        text.bind("<End>", lambda _: text.yview_moveto(1) or "break")
        # Copying needs the focus, which a click does not give to such text everywhere
        text.bind("<Button-1>", lambda _: text.focus_set(), add="+")

    def _scroll(self, step: int) -> str:
        self.text.yview_scroll(step, "units")
        return "break"

    def _write(self, blocks: list[Block]) -> None:
        for block in blocks:
            if block.kind == "heading":
                self._heading(block)
            elif block.kind == "table":
                self._table(block)
            elif block.kind == "item":
                marker = BULLET if block.marker == "-" else block.marker
                self._put([Span(f"{marker}\t"), *block.spans, Span("\n")], "item")
            elif block.kind == "code":
                self._put([Span(f"{block.text}\n")], "console")
                self._put([Span("\n")], "gap")
            else:
                self._put([*block.spans, Span("\n")], "paragraph")

        self.text.configure(state="disabled")

    def _heading(self, block: Block) -> None:
        topic = slug(block.text)
        self.text.mark_set(topic, "end-1c")
        self.text.mark_gravity(topic, "left")
        self._put([Span(f"{block.text}\n")], f"heading{min(block.level, TOPIC)}")

        if block.level not in {SECTION, TOPIC}:
            return

        style = "Section.Topic.Toolbutton" if block.level == SECTION else "Topic.Toolbutton"
        button = ttk.Button(
            self.topics.inner, text=block.text, style=style, command=lambda: self.show(topic)
        )
        button.pack(fill="x")
        button.bind("<FocusIn>", lambda _: self.topics.reveal(button))
        self.buttons[topic] = button

    # The columns are tab stops, so only the last one can wrap
    def _table(self, block: Block) -> None:
        tag = f"table{len(self.tables)}"
        self.tables.append(tag)
        strong = tkfont.nametofont(theme.HEADING_FONT, root=self)
        stops: list[int] = []
        at = CELL

        for column in range(max(len(row) for row in block.rows) - 1):
            cells = [plain(row[column]) for row in block.rows if column < len(row)]
            at += max(strong.measure(cell) for cell in cells) + GUTTER
            stops.append(at)

        self.text.tag_configure(tag, tabs=stops, lmargin1=CELL, lmargin2=at, rmargin=CELL)

        for index, row in enumerate(block.rows):
            for column, cell in enumerate(row):
                look = "header" if index == 0 else "first" if column == 0 else ""
                end = "\n" if column == len(row) - 1 else "\t"
                self._put([*cell, Span(end)], "row", tag, look)

        self._put([Span("\n")], "gap")

    def _put(self, spans: list[Span], *tags: str) -> None:
        for span in spans:
            looks = [tag for tag in (*tags, span.look) if tag]

            if span.look == "link":
                link = f"link-{span.to}"
                looks.append(link)
                self.text.tag_bind(link, "<Button-1>", lambda _, to=span.to: self.follow(to))

            self.text.insert("end", span.text, looks)

    def follow(self, to: str) -> None:
        if to.startswith("#"):
            self.show(to[1:])
        else:
            self.browse(to)

    def _recolour(self) -> None:
        c, text = theme.colours(self), self.text
        text.configure(
            background=c["panel"],
            foreground=c["text"],
            selectbackground=c["accent"],
            selectforeground=c["accent_text"],
            inactiveselectbackground=c["selected"],
        )
        title, strong = theme.TITLE_FONT, theme.HEADING_FONT
        text.tag_configure("heading1", font=title, foreground=c["heading"], spacing3=10)
        text.tag_configure("heading2", font=title, foreground=c["heading"], spacing1=26, spacing3=8)
        text.tag_configure(
            "heading3", font=strong, foreground=c["heading"], spacing1=16, spacing3=6
        )
        text.tag_configure("paragraph", spacing2=3, spacing3=10)
        text.tag_configure(
            "item", tabs=(INDENT,), lmargin1=2, lmargin2=INDENT, spacing2=3, spacing3=6
        )
        text.tag_configure("row", background=c["rail"], spacing1=5, spacing2=2, spacing3=5)
        text.tag_configure("header", font=strong, foreground=c["muted"])
        text.tag_configure("first", font=strong)
        text.tag_configure("gap", font=theme.SMALL_FONT)
        text.tag_configure("strong", font=strong, foreground=c["heading"])
        text.tag_configure("code", font="TkFixedFont", foreground=c["paint"])
        text.tag_configure(
            "console",
            font="TkFixedFont",
            foreground=c["paint"],
            background=c["field"],
            lmargin1=CELL,
            lmargin2=CELL,
            spacing1=8,
            spacing3=8,
        )
        text.tag_configure("link", foreground=c["link"], underline=True)
        text.tag_bind("link", "<Enter>", lambda _: text.configure(cursor="hand2"))
        text.tag_bind("link", "<Leave>", lambda _: text.configure(cursor="arrow"))
        text.tag_raise("sel")

    # The list marks the section at the top of the page
    def _scrolled(self, first: float | str, last: float | str) -> None:
        self.scrollbar.set(first, last)
        top = self.text.index("@0,40")
        above = [topic for topic in self.buttons if self.text.compare(topic, "<=", top)]
        current = above[-1] if above else next(iter(self.buttons), "")

        for topic, button in self.buttons.items():
            button.state(["selected" if topic == current else "!selected"])
