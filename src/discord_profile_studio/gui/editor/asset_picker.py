import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.core.validation import validate_client_id
from discord_profile_studio.gui.components.background import run_in_background
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledCombo,
    LabelledEntry,
    side_by_side,
)
from discord_profile_studio.gui.errors import unexpected
from discord_profile_studio.models.presence import Asset
from discord_profile_studio.rpc.assets import application_assets, forget_assets

LOADING = tr("Loading the image names...")
EMPTY = tr("This application has no uploaded images")
CHANGED = tr("The client ID changed while the names loaded, load them again")


class AssetPicker(ttk.Frame):
    label: str
    client_id: Callable[[], str]
    key: LabelledCombo
    text: LabelledEntry
    url: LabelledEntry
    notice: tk.StringVar
    load_button: ttk.Button
    notice_label: ttk.Label

    # client_id is read on each use, it changes while the user types
    def __init__(self, master: tk.Misc, label: str, client_id: Callable[[], str]) -> None:
        super().__init__(master, style="Panel.TFrame")
        self.label = label
        self.client_id = client_id
        # Set by the window, called after image names were loaded
        self.on_listed: Callable[[], None] = lambda: None
        self.key = LabelledCombo(self, label, editable=True, stacked=True, surface="Panel")
        self.pair = ttk.Frame(self, style="Panel.TFrame")
        self.text = LabelledEntry(
            self.pair,
            tr("{label} text", label=label),
            limit=None,
            stacked=True,
            surface="Panel",
            caption=tr("Text on hover"),
        )
        self.url = LabelledEntry(
            self.pair,
            tr("{label} link", label=label),
            limit=None,
            stacked=True,
            surface="Panel",
            caption=tr("Link"),
        )
        # How loading the names went, apart from the marks on the fields
        self.notice = tk.StringVar()
        self._generation: int = 0

    def build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.key.build()
        self.key.grid(row=0, column=0, sticky="ew")
        # Inside the field, so it stays level with the entry when a problem shows below
        self.load_button = ttk.Button(
            self.key, text=tr("Load names"), style="Panel.TButton", command=self.browse
        )
        self.load_button.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        # The problem wraps at the width of the whole field, mark() keeps the span
        self.key.note.grid(columnspan=2)
        self.key.note.grid_remove()

        self.notice_label = ttk.Label(self, textvariable=self.notice, justify="left", width=1)
        self.notice_label.grid(row=1, column=0, sticky="ew")
        self.notice_label.grid_remove()
        self.bind("<Configure>", lambda event: self._wrap(event.width))

        self.text.build()
        self.url.build()
        self.pair.grid(row=2, column=0, sticky="ew", pady=(STACK_GAP, 0))
        side_by_side(self.pair, self.text, self.url)

    def load(self, asset: Asset) -> None:
        self.reset()
        self.key.variable.set(asset.key)
        self.text.variable.set(asset.text)
        self.url.variable.set(asset.url)

    def value(self) -> Asset:
        return Asset(
            key=self.key.variable.get(),
            text=self.text.variable.get(),
            url=self.url.variable.get(),
        )

    # Drops the listed names and any listing still running, the typed values stay
    def reset(self) -> None:
        self._generation += 1
        self.key.set_values([])
        self.load_button.state(["!disabled"])
        self._notify("")

    def browse(self) -> None:
        self.reset()
        client_id = self.client_id()
        problem = validate_client_id(client_id)

        if problem is not None:
            self._notify(tr("Client ID: {problem}", problem=problem), error=True)
            return

        generation = self._generation

        def work() -> dict[str, str] | str:
            # A kept listing would never show an image uploaded since
            forget_assets()
            return application_assets(client_id)

        self.load_button.state(["disabled"])
        self._notify(LOADING)
        run_in_background(
            self, work, lambda result: self._listed(result, client_id, generation), "dps-assets"
        )

    def _listed(
        self, result: dict[str, str] | str | Exception, client_id: str, generation: int
    ) -> None:
        if generation != self._generation:
            return

        self.load_button.state(["!disabled"])

        if client_id != self.client_id():
            self._notify(CHANGED)
        elif isinstance(result, Exception):
            self._notify(unexpected(result), error=True)
        elif isinstance(result, str):
            self._notify(result, error=True)
        elif not result:
            self._notify(EMPTY)
        else:
            self.key.set_values(sorted(result))
            self._notify(tr("Image names loaded: {count}", count=len(result)))
            self.on_listed()

    def _notify(self, text: str, *, error: bool = False) -> None:
        self.notice.set(text)
        self.notice_label.configure(style="Panel.Error.TLabel" if error else "Panel.Muted.TLabel")

        if text:
            self.notice_label.grid()
        else:
            self.notice_label.grid_remove()

    def _wrap(self, width: int) -> None:
        self.notice_label.configure(wraplength=max(width - LABEL_EDGES, NOTE_MIN_WRAP))
