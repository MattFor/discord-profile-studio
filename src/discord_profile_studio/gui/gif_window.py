import time
import tkinter as tk
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from itertools import accumulate
from threading import Event as Flag
from tkinter import font as tkfont, ttk
from typing import TYPE_CHECKING

from download_gifs import Event
from PIL import Image, ImageOps, ImageTk

from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.paths import cache_dir
from discord_profile_studio.gui import motion, theme
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.entry import bind_select_all
from discord_profile_studio.gui.components.status_bar import sentence
from discord_profile_studio.gui.favourites.item import shorten
from discord_profile_studio.gui.files import open_files, open_folder
from discord_profile_studio.gui.preview.images import ImageStore, shaped
from discord_profile_studio.storage import gifs
from discord_profile_studio.storage.gifs import Gif

if TYPE_CHECKING:
    from pathlib import Path

COLUMNS, ROWS = 5, 4
PAGE = COLUMNS * ROWS
TILE = (132, 92)
CORNER = 6
VIEW = (320, 300)
# Pictures of a GIF that a tile keeps, a whole page of them has to fit into the memory
LOOP = 150
MOVES = 2
TURN_MS = 10
POLL_MS = 200
SEARCH_MS = 200
HELP = "https://dps.mattfor.com/guide.html#favourite-gifs"
EMPTY = tr(
    "Discord keeps only links to favourite GIFs, and many links stop working. A list from Discord "
    "brings the GIFs here, to view them and to save them as files."
)


# A GIF that plays in its tile, by the clock that all tiles share
class Reel:
    def __init__(self, master: tk.Misc, frames: list[tuple[Image.Image, int]]) -> None:
        self.frames = [frame for frame, _ in frames]
        self.ends = list(accumulate(stays for _, stays in frames))
        self.photo = ImageTk.PhotoImage(self.frames[0], master=master)
        self.at = 0

    def turn(self, now: float) -> None:
        at = bisect_right(self.ends, now % self.ends[-1])

        if at != self.at:
            self.photo.paste(self.frames[at])
            self.at = at


# The favourite GIFs of the Discord account, in a window beside the studio
class GifWindow(tk.Toplevel):
    tiles: list[ttk.Button]
    view: ttk.Label

    def __init__(self, master: tk.Tk, browse: Callable[[str], None]) -> None:
        super().__init__(master)
        self.owner = master
        self.browse = browse
        self.withdraw()
        self.title(tr("Favourite GIFs"))
        self.images: ImageStore = ImageStore(cache_dir(), self, self._draw)
        self.all: list[Gif] = []
        self.shown: list[Gif] = []
        self.files: dict[str, Path] = {}
        self.first: int = 0
        self.picked: Gif | None = None
        self.wanted = tk.StringVar(self)
        self.place = tk.StringVar(self)
        self.name = tk.StringVar(self)
        self.state_text = tk.StringVar(self)
        self.report = tk.StringVar(self)
        self.search_job: str | None = None
        # The pictures of the one that plays, and the next change
        self.reel: list[tuple[Image.Image, int]] = []
        self.drawn: ImageTk.PhotoImage | None = None
        self.play_job: str | None = None
        # The saved GIFs on this page, None for one that does not move
        self.reels: dict[Path, Reel | None] = {}
        self.loading: bool = False
        self.turn_job: str | None = None
        # Set to end the run that saves, None while none runs
        self.saving: Flag | None = None
        self.ended: Counter[str] = Counter()

    def build(self) -> None:
        self.resizable(width=False, height=False)
        self.font = tkfont.nametofont("TkDefaultFont", root=self)
        self.blank = tk.PhotoImage(master=self, width=TILE[0], height=TILE[1])
        self.empty_view = tk.PhotoImage(master=self, width=VIEW[0], height=VIEW[1])
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        self._build_top(body)
        self.middle = ttk.Frame(body)
        self.middle.pack(fill="both", expand=True, pady=(12, 0))
        self._build_grid(self.middle)
        self._build_side(self.middle)
        ttk.Label(body, textvariable=self.report).pack(anchor="w", pady=(12, 0))

        self.wanted.trace_add("write", lambda *_: self._search_soon())
        self.bind("<Escape>", lambda _: self.close())
        self.bind("<Next>", lambda _: self.turn(1))
        self.bind("<Prior>", lambda _: self.turn(-1))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<<ThemeChanged>>", lambda e: self._recolour() if e.widget is self else None)
        self._recolour()
        self.refresh()

    def _build_top(self, body: ttk.Frame) -> None:
        top = ttk.Frame(body)
        top.pack(fill="x")
        ttk.Label(top, text=tr("Find")).pack(side="left", padx=(0, 8))
        self.search = ttk.Entry(top, textvariable=self.wanted, width=26)
        self.search.pack(side="left")
        bind_select_all(self.search)
        ttk.Button(top, text=tr("Open list..."), command=self.open_list).pack(side="right")
        ttk.Button(top, text=tr("Folder..."), command=self.choose_folder).pack(
            side="right", padx=(0, 8)
        )

    def _build_grid(self, body: ttk.Frame) -> None:
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        grid = ttk.Frame(left)
        grid.pack()
        self.tiles = []

        for i in range(PAGE):
            tile = ttk.Button(
                grid,
                compound="top",
                text="\n",
                image=self.blank,
                command=lambda i=i: self.pick(self.shown[self.first + i]),
            )
            tile.grid(row=i // COLUMNS, column=i % COLUMNS, padx=3, pady=3, sticky="nsew")
            self.tiles.append(tile)

        # A page with fewer of them moves nothing
        grid.update_idletasks()
        grid.configure(width=grid.winfo_reqwidth(), height=grid.winfo_reqheight())
        grid.grid_propagate(flag=False)

        foot = ttk.Frame(left)
        foot.pack(fill="x", pady=(10, 0))
        self.back = ttk.Button(foot, text=tr("Previous"), command=lambda: self.turn(-1))
        self.back.pack(side="left")
        self.next = ttk.Button(foot, text=tr("Next"), command=lambda: self.turn(1))
        self.next.pack(side="left", padx=8)
        ttk.Label(foot, textvariable=self.place).pack(side="left", padx=(8, 0))

    def _build_side(self, body: ttk.Frame) -> None:
        side = ttk.Frame(body, style="Panel.TFrame", padding=16)
        side.pack(side="right", fill="y", padx=(16, 0))
        self.view = ttk.Label(side, style="Panel.TLabel", image=self.empty_view, anchor="center")
        self.view.pack()
        ttk.Label(
            side, textvariable=self.name, style="Panel.Title.TLabel", wraplength=VIEW[0]
        ).pack(anchor="w", pady=(12, 0))
        ttk.Label(
            side, textvariable=self.state_text, style="Panel.Muted.TLabel", wraplength=VIEW[0]
        ).pack(anchor="w", pady=(4, 0))

        self.save_all_button = ttk.Button(side, command=self.save_all, style="Panel.TButton")
        self.save_all_button.pack(side="bottom", fill="x")
        self.page_button = ttk.Button(
            side, text=tr("Open its page"), command=self.open_page, style="Panel.TButton"
        )
        self.page_button.pack(side="bottom", fill="x", pady=8)
        self.save_button = ttk.Button(
            side, text=tr("Save"), command=self.save_picked, style="Panel.Accent.TButton"
        )
        self.save_button.pack(side="bottom", fill="x")

    def _recolour(self) -> None:
        self.configure(background=theme.colours(self)["background"])

    # Reads the list and the folder again
    def refresh(self) -> None:
        try:
            self.all = gifs.load()
            self.files = gifs.saved(gifs.folder())
        except StudioError as e:
            self.report.set(sentence(str(e)))

        self._search()

    def _search_soon(self) -> None:
        if self.search_job is not None:
            self.after_cancel(self.search_job)

        self.search_job = self.after(SEARCH_MS, self._search)

    def _search(self) -> None:
        self.search_job = None
        words = self.wanted.get().casefold().split()
        found = [gif for gif in self.all if all(word in gif.name.casefold() for word in words)]
        # Nothing is to be seen of the dead ones
        self.shown = sorted(found, key=self._dead)
        self.first = 0

        if self.picked not in self.shown:
            self._unpick()

        self._draw()

    def turn(self, by: int) -> None:
        first = self.first + by * PAGE

        if 0 <= first < len(self.shown):
            self.first = first
            self._draw()

    def _draw(self) -> None:
        self.images.wanted.clear()
        page = self.shown[self.first : self.first + PAGE]
        files = {self.files.get(gif.stem) for gif in page}
        self.reels = {file: reel for file, reel in self.reels.items() if file in files}

        for i, tile in enumerate(self.tiles):
            if i >= len(page):
                tile.grid_remove()
                continue

            gif = page[i]
            address = gifs.picture(gif, large=False)
            file = self.files.get(gif.stem)
            source = file or (None if gif.expired else address)
            reel = self.reels.get(file) if file else None

            if reel is not None:
                image = reel.photo
            else:
                image = None if source is None else self.images.rounded(source, TILE, CORNER)

            tile.configure(
                image=image or self.blank,
                text=f"{shorten(gif.name, self.font, TILE[0])}\n{self._state(gif, source)}",
                style="Accent.TButton" if gif == self.picked else "TButton",
            )
            tile.grid()

        self.images.prune()
        last = self.first + len(page)
        self.back.state(["!disabled" if self.first else "disabled"])
        self.next.state(["!disabled" if last < len(self.shown) else "disabled"])
        self.place.set(
            tr(
                "{first} to {last} of {count}",
                first=self.first + 1,
                last=last,
                count=len(self.shown),
            )
            if page
            else ""
        )
        self._controls()
        self._load_reels(page)

    # One after the other, a page of long ones would take every core
    def _load_reels(self, page: list[Gif]) -> None:
        if self.loading or not motion.enabled():
            return

        files = (self.files.get(gif.stem) for gif in page)
        left = [
            file
            for file in files
            if file and file not in self.reels and file.suffix.lower() in gifs.MOVING
        ]

        if not left:
            return

        file = left[0]
        self.loading = True

        def work() -> list[tuple[Image.Image, int]]:
            return list(gifs.frames(file, lambda image: shaped(image, TILE, CORNER), LOOP))

        def loaded(result: list[tuple[Image.Image, int]] | Exception) -> None:
            self.loading = False
            # A broken file keeps the look that its still picture has
            frames = [] if isinstance(result, Exception) else result
            self.reels[file] = Reel(self, frames) if len(frames) >= MOVES else None
            self._draw()

            if self.turn_job is None:
                self._turn_reels()

        run_in_background(self, work, loaded, "dps-gif-tile")

    def _turn_reels(self) -> None:
        reels = [reel for reel in self.reels.values() if reel is not None]
        now = time.monotonic() * 1000

        if self.winfo_viewable():
            for reel in reels:
                reel.turn(now)

        # A full page of fast ones leaves two thirds of the time to the window
        wait = max(TURN_MS, round(2 * (time.monotonic() * 1000 - now)))
        self.turn_job = self.after(wait, self._turn_reels) if reels and motion.enabled() else None

    def _dead(self, gif: Gif) -> bool:
        return gif.expired and gif.stem not in self.files

    def _state(self, gif: Gif, source: "Path | str | None") -> str:
        if gif.stem in self.files:
            return tr("Saved")

        if gif.expired:
            return tr("Link expired")

        if source is None:
            return tr("Video")

        return tr("No picture") if self.images.has_failed(str(source), TILE, CORNER) else ""

    def _controls(self) -> None:
        gif, busy = self.picked, self.saving is not None
        savable = gif is not None and gif.stem not in self.files and not gif.expired and not busy
        self.save_button.state(["!disabled" if savable else "disabled"])
        self.page_button.state(["!disabled" if gif is not None else "disabled"])
        self.save_all_button.configure(text=tr("Stop") if busy else tr("Save all"))
        self.save_all_button.state(["!disabled" if self.all else "disabled"])

        if gif is None:
            self.name.set("" if self.all else tr("No list yet"))
            self.state_text.set("" if self.all else EMPTY)
            self.page_button.configure(
                text=tr("Open its page") if self.all else tr("How to get the list")
            )
            self.page_button.state(["disabled" if self.all else "!disabled"])
        else:
            self.page_button.configure(text=tr("Open its page"))

    def pick(self, gif: Gif) -> None:
        self._unpick()
        self.picked = gif
        self.name.set(gif.name)
        file = self.files.get(gif.stem)

        if file is None and gif.expired:
            self.state_text.set(
                tr("Discord ends its links after a day. A new list from Discord has a fresh one.")
            )
            self._draw()
            return

        self.state_text.set(tr("Loading"))
        self._draw()
        cache = self.images.cache

        def work() -> list[tuple[Image.Image, int]]:
            path = gifs.playable(gif, file, cache, VIEW[0])
            return list(gifs.frames(path, lambda image: ImageOps.contain(image, VIEW)))

        def loaded(result: list[tuple[Image.Image, int]] | Exception) -> None:
            if self.picked != gif:
                return

            if isinstance(result, Exception):
                self.state_text.set(sentence(str(result)))
                return

            self.state_text.set("" if file is None else tr("Saved as {name}", name=file.name))
            self.reel = result
            self._play(0)

        run_in_background(self, work, loaded, "dps-gif")

    def _unpick(self) -> None:
        self.picked = None
        self.reel = []
        self.name.set("")
        self.state_text.set("")

        if self.play_job is not None:
            self.after_cancel(self.play_job)
            self.play_job = None

        self.view.configure(image=self.empty_view)
        self.drawn = None

    # One picture is in Tk at a time, a long GIF would fill its memory
    def _play(self, at: int) -> None:
        frame, stays = self.reel[at]
        whole = Image.new("RGBA", VIEW)
        whole.paste(frame, ((VIEW[0] - frame.width) // 2, (VIEW[1] - frame.height) // 2))
        self.drawn = ImageTk.PhotoImage(whole, master=self)
        self.view.configure(image=self.drawn)
        self.play_job = (
            self.after(stays, self._play, (at + 1) % len(self.reel)) if len(self.reel) > 1 else None
        )

    def open_page(self) -> None:
        self.browse(self.picked.page if self.picked is not None else HELP)

    def open_list(self) -> None:
        found = open_files(
            self, tr("Open a list of favourite GIFs"), [(tr("Lists"), ("*.json",))], several=False
        )

        if not found:
            return

        try:
            count = len(gifs.keep(found[0]))
        except (StudioError, OSError) as e:
            self.report.set(sentence(str(e)))
            return

        self.report.set(tr("GIFs in the list: {count}", count=count))
        self.refresh()

    def choose_folder(self) -> None:
        found = open_folder(self, tr("Folder for the GIFs"))

        if found is None:
            return

        try:
            settings = config.load()
            settings.gif_folder = str(found)
            config.save(settings)
        except StudioError as e:
            self.report.set(sentence(str(e)))
            return

        self.report.set(tr("The GIFs go to {folder}", folder=found))
        self.refresh()

    def save_picked(self) -> None:
        if self.picked is not None:
            self._save([self.picked])

    # Stops the run while one is on its way
    def save_all(self) -> None:
        if self.saving is not None:
            self.saving.set()
            self.report.set(tr("Stopping after the current files"))
            return

        left = [gif for gif in self.all if gif.stem not in self.files and not gif.expired]

        if left:
            self._save(left)
        else:
            self.report.set(tr("Every GIF with a working link is saved"))

    def _save(self, wanted: Sequence[Gif]) -> None:
        if self.saving is not None:
            return

        stop = self.saving = Flag()
        ended = self.ended = Counter()
        where = gifs.folder()

        def on_event(event: Event) -> None:
            ended[event.status] += 1

        def progress() -> None:
            if self.saving is stop:
                if not stop.is_set():
                    self.report.set(
                        tr("Saving {done} of {count}", done=ended.total(), count=len(wanted))
                    )

                self.after(POLL_MS, progress)

        def finished(result: object) -> None:
            self.saving = None
            lost = ended.total() - ended["saved"]

            if isinstance(result, Exception):
                self.report.set(sentence(str(result)))
            elif lost:
                self.report.set(
                    tr(
                        "Saved in {folder}: {count}. Not reached: {lost}",
                        folder=where,
                        count=ended["saved"],
                        lost=lost,
                    )
                )
            else:
                self.report.set(
                    tr("Saved in {folder}: {count}", folder=where, count=ended["saved"])
                )

            picked = self.picked
            self.files = gifs.saved(where)
            self._draw()

            if picked is not None and picked.stem in self.files:
                self.state_text.set(tr("Saved as {name}", name=self.files[picked.stem].name))

        run_in_background(self, lambda: gifs.save(wanted, where, on_event, stop), finished)
        progress()
        self._controls()

    def reveal(self) -> None:
        if not self.winfo_ismapped():
            self.geometry(f"+{self.owner.winfo_rootx() + 40}+{self.owner.winfo_rooty() + 20}")

        self.deiconify()
        self.lift()
        self.search.focus_set()

    def close(self) -> None:
        if self.saving is not None:
            self.saving.set()

        self._unpick()

        if self.turn_job is not None:
            self.after_cancel(self.turn_job)

        self.images.close()
        self.destroy()
