import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledCombo,
    LabelledEntry,
    Placing,
)
from discord_profile_studio.models.widget import FieldType, Surface
from discord_profile_studio.widgets.api import NAME_LIMIT
from discord_profile_studio.widgets.design import (
    LABEL_LIMIT,
    MAX_STATS,
    STAT_KINDS,
    design,
    statistics,
)

GAP = 8
PANEL: Placing = {"stacked": True, "surface": "Panel"}
HINT = tr(
    "The top shows a title, a subtitle and a picture. Below come up to six statistics, or a "
    "progress bar when all of them stay empty. The values are filled in on the next page."
)
KIND_NAMES = {
    FieldType.TEXT: tr("Text"),
    FieldType.NUMBER: tr("Number"),
    FieldType.IMAGE: tr("Image"),
    FieldType.DURATION: tr("Duration"),
}
KINDS = {KIND_NAMES[kind]: kind for kind in STAT_KINDS}


# Makes the layout of a widget; nothing is sent to Discord from here
class DesignForm(ttk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        name: str,
        surfaces: dict[str, Surface],
        done: Callable[[str, dict[str, Surface]], None],
        cancelled: Callable[[], None],
    ) -> None:
        super().__init__(master, style="Panel.TFrame")
        self.start: tuple[str, dict[str, Surface]] = (name, surfaces)
        self.done: Callable[[str, dict[str, Surface]], None] = done
        self.cancelled: Callable[[], None] = cancelled
        self.stats: list[tuple[LabelledEntry, LabelledCombo]] = []
        self.status: tk.StringVar = tk.StringVar(self)

    def build(self) -> None:
        name, surfaces = self.start
        self.name = LabelledEntry(self, tr("Widget name"), limit=NAME_LIMIT, **PANEL)
        self.name.build()
        self.name.variable.set(name)
        self.name.pack(fill="x")
        self._text(HINT, "Panel.Muted.TLabel")
        known = statistics(surfaces)

        for position in range(MAX_STATS):
            row = ttk.Frame(self, style="Panel.TFrame")
            row.pack(fill="x", pady=(STACK_GAP, 0))
            label = LabelledEntry(
                row, tr("Statistic {number}", number=position + 1), limit=LABEL_LIMIT, **PANEL
            )
            kind = LabelledCombo(row, tr("Type"), list(KINDS), **PANEL)
            text, chosen = known[position] if position < len(known) else ("", STAT_KINDS[1])
            label.build()
            kind.build()
            label.variable.set(text)
            kind.variable.set(KIND_NAMES[chosen])
            kind.combo.configure(width=max(map(len, KINDS)))
            kind.pack(side="right", padx=(GAP, 0))
            label.pack(side="left", fill="x", expand=True)
            self.stats.append((label, kind))

        self._text("", "Panel.Error.TLabel").configure(textvariable=self.status)
        bar = ttk.Frame(self, style="Panel.TFrame")
        bar.pack(fill="x", pady=(GAP, 0))
        self.finish = ttk.Button(
            bar, text=tr("Use layout"), style="Panel.Accent.TButton", command=self.use
        )
        self.finish.pack(side="left")
        cancel = ttk.Button(bar, text=tr("Cancel"), style="Panel.TButton", command=self.cancelled)
        cancel.pack(side="left", padx=(GAP, 0))

        for key in ("<Return>", "<KP_Enter>"):
            self.name.entry.bind(key, lambda _: self.use())

    def use(self) -> None:
        name = self.name.variable.get().strip()

        if not name:
            self.status.set(tr("The widget needs a name"))
            self.name.entry.focus_set()
            return

        stats = [
            (label.variable.get().strip(), KINDS[kind.variable.get()])
            for label, kind in self.stats
            if label.variable.get().strip()
        ]

        try:
            surfaces = design(stats)
        except WidgetError as e:
            text = str(e)
            self.status.set(text[:1].upper() + text[1:])
            return

        self.done(name, surfaces)

    # width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
    def _text(self, text: str, style: str) -> ttk.Label:
        label = ttk.Label(self, text=text, style=style, justify="left", width=1)
        label.pack(fill="x", pady=(STACK_GAP, 0))
        label.bind(
            "<Configure>",
            lambda event: label.configure(wraplength=max(event.width - LABEL_EDGES, NOTE_MIN_WRAP)),
        )
        return label
