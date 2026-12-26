import tkinter as tk
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.components.entry import bind_select_all
from discord_profile_studio.gui.components.prompt import attach, centre
from discord_profile_studio.gui.components.status_bar import sentence
from discord_profile_studio.storage import languages

WIDTH = 34
ROWS = 12
WRAP = 300


def _label(language: languages.Language) -> str:
    if language.name == language.english:
        return language.name

    return f"{language.name}  ({language.english})"


# The list of the languages. One that is not on this computer is downloaded first, and the dialog
# stays open until that worked
class LanguageDialog(tk.Toplevel):
    search: ttk.Entry
    list: tk.Listbox
    use: ttk.Button

    def __init__(self, parent: tk.Misc, chosen: str) -> None:
        super().__init__(parent)
        self.withdraw()
        self.owner = parent.winfo_toplevel()
        self.chosen = chosen
        self.result: str | None = None
        self.wanted = tk.StringVar(self)
        self.status = tk.StringVar(self)
        self.known: list[languages.Language] = list(languages.offered().values())
        self.shown: list[languages.Language] = []
        self.title(tr("Language"))

    def build(self) -> None:
        self.resizable(width=False, height=False)
        attach(self, self.owner)

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text=tr("Find a language")).pack(anchor="w")
        self.search = ttk.Entry(body, textvariable=self.wanted, width=WIDTH)
        self.search.pack(fill="x", pady=(6, 10))
        bind_select_all(self.search)

        rows = ttk.Frame(body)
        rows.pack(fill="both", expand=True)
        self.list = tk.Listbox(
            rows, height=ROWS, activestyle="none", exportselection=False, borderwidth=0
        )
        self.list.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(rows, command=self.list.yview)
        bar.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=bar.set)

        ttk.Label(body, textvariable=self.status, wraplength=WRAP).pack(anchor="w", pady=(10, 0))

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(10, 0))
        self.use = ttk.Button(buttons, text=tr("Use"), style="Accent.TButton", command=self.pick)
        self.use.pack(side="right")
        cancel = ttk.Button(buttons, text=tr("Cancel"), command=self.destroy)
        cancel.pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _: self.pick())
        self.bind("<Escape>", lambda _: self.destroy())
        self.list.bind("<Double-Button-1>", lambda _: self.pick())
        self.search.bind("<Down>", lambda _: self._move(1))
        self.search.bind("<Up>", lambda _: self._move(-1))
        self.wanted.trace_add("write", lambda *_: self._fill())
        self._fill()

    def _fill(self) -> None:
        wanted = self.wanted.get().strip().casefold()
        self.shown = [
            language
            for language in self.known
            if wanted in f"{language.name} {language.english} {language.code}".casefold()
        ]
        self.list.delete(0, "end")
        self.list.insert("end", *map(_label, self.shown))
        codes = [language.code for language in self.shown]
        self._select(codes.index(self.chosen) if self.chosen in codes else 0)

    def _select(self, index: int) -> None:
        self.list.selection_clear(0, "end")
        self.list.selection_set(index)
        self.list.see(index)

    def _move(self, by: int) -> str:
        selected = self._selected()
        self._select(min(max((selected or 0) + by, 0), max(len(self.shown) - 1, 0)))
        return "break"

    def _selected(self) -> int | None:
        selection: tuple[int, ...] = self.list.curselection()
        return selection[0] if selection else None

    def pick(self) -> None:
        index = self._selected()

        if index is None or index >= len(self.shown) or self.use.instate(["disabled"]):
            return

        code = self.shown[index].code

        def finished(result: Exception | None) -> None:
            if result is None:
                self.result = code
                self.destroy()
                return

            self.status.set(sentence(str(result)))
            self.use.state(["!disabled"])

        if languages.installed(code):
            finished(None)
            return

        self.use.state(["disabled"])
        self.status.set(tr("Downloading {name}...", name=self.shown[index].name))
        run_in_background(self, lambda: languages.install(code), finished)

    # Modal until it is closed, None when nothing was picked
    def show(self) -> str | None:
        self.update_idletasks()
        self.geometry("+{}+{}".format(*centre(self, self.owner)))
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        self.search.focus_set()
        self.wait_window()
        return self.result
