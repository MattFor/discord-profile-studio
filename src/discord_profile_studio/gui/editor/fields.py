import tkinter as tk
from collections.abc import Sequence
from tkinter import font as tkfont, ttk
from typing import TypedDict, Unpack

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components.entry import bind_select_all

LABEL_WIDTH = 20
# Pixels a note under the entry may never wrap narrower than
NOTE_MIN_WRAP = 120
# Pixels a label keeps around its text, wraplength does not count them
LABEL_EDGES = 4
# Characters two fields need to stand side by side, narrower than that they stack
PAIR_WIDTH = 50
PAIR_GAP = 14
STACK_GAP = 18

# The TCombobox class bindings without the wheel, which then reaches the form around the field
COMBO_TAG = "FormCombobox"
WHEEL_EVENTS = ("MouseWheel", "TouchpadScroll", "Button-4", "Button-5")


# stacked puts the caption on top, surface names the styles to use, e.g. "Panel"
class Placing(TypedDict, total=False):
    stacked: bool
    surface: str


# caption is shown in place of the label, which still names the field in messages
class Look(Placing, total=False):
    caption: str


class LabelledField(ttk.Frame):
    label: str
    caption: ttk.Label
    variable: tk.StringVar
    problem: tk.StringVar
    entry: ttk.Entry
    note: ttk.Label
    stacked: bool

    def __init__(self, master: tk.Misc, label: str, **look: Unpack[Look]) -> None:
        surface = look.get("surface", "")
        self.prefix = f"{surface}." if surface else ""
        super().__init__(master, style=f"{self.prefix}TFrame")
        self.label = label
        self.shown = look.get("caption", label)
        self.stacked = look.get("stacked", False)
        self.variable = tk.StringVar()
        # Shown under the entry while the value has a problem
        self.problem = tk.StringVar()

    def build(self) -> None:
        # Long names wrap inside the label column instead of being cut off
        wrap = tkfont.nametofont("TkDefaultFont", root=self).measure("0") * LABEL_WIDTH
        column = 0 if self.stacked else 1

        self.caption = ttk.Label(self, text=self.shown, style=f"{self.prefix}TLabel")

        if self.stacked:
            self.caption.configure(width=1)
            gap = 5 if self.prefix else 2
            self.caption.grid(row=0, column=0, sticky="ew", pady=(0, gap))
        else:
            self.caption.configure(width=LABEL_WIDTH, wraplength=wrap)
            self.caption.grid(row=0, column=0, sticky="w")

        self.entry = self._control()
        bind_select_all(self.entry)
        self.entry.grid(row=int(self.stacked), column=column, sticky="ew")
        # width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
        self.note = ttk.Label(
            self,
            textvariable=self.problem,
            style=f"{self.prefix}Error.TLabel",
            justify="left",
            width=1,
        )
        self.columnconfigure(column, weight=1)
        offset = 0 if self.stacked else self.caption.winfo_reqwidth()
        self.bind("<Configure>", lambda event: self._wrap(event.width - offset))

    def mark(self, problem: str | None) -> None:
        self.problem.set(problem or "")

        if problem:
            column = 0 if self.stacked else 1
            self.note.grid(row=int(self.stacked) + 1, column=column, sticky="ew")
            self.entry.state(["invalid"])
        else:
            self.note.grid_remove()
            self.entry.state(["!invalid"])

    def _control(self) -> ttk.Entry:
        return ttk.Entry(self, textvariable=self.variable, style=f"{self.prefix}TEntry")

    def _wrap(self, width: int) -> None:
        wrap = max(width - LABEL_EDGES, NOTE_MIN_WRAP)
        self.note.configure(wraplength=wrap)

        if self.stacked:
            self.caption.configure(wraplength=wrap)


class LabelledEntry(LabelledField):
    limit: int | None

    # limit None keeps every character, e.g. for long image URLs
    def __init__(
        self,
        master: tk.Misc,
        label: str,
        limit: int | None = 128,
        **look: Unpack[Look],
    ) -> None:
        super().__init__(master, label, **look)
        self.limit = limit

    def build(self) -> None:
        super().build()
        self.variable.trace_add("write", self._clip)

    def _clip(self, *_: object) -> None:
        value = self.variable.get()

        if self.limit is not None and len(value) > self.limit:
            self.variable.set(value[: self.limit])


class LabelledCombo(LabelledField):
    values: list[str]
    editable: bool
    combo: ttk.Combobox

    def __init__(
        self,
        master: tk.Misc,
        label: str,
        values: Sequence[str] = (),
        *,
        editable: bool = False,
        **look: Unpack[Look],
    ) -> None:
        super().__init__(master, label, **look)
        self.values = list(values)
        self.editable = editable

    # Changes the choices only, the current value stays
    def set_values(self, values: Sequence[str]) -> None:
        self.values = list(values)
        self.combo.configure(values=self.values)

    def _control(self) -> ttk.Entry:
        self.combo = ttk.Combobox(
            self,
            textvariable=self.variable,
            values=self.values,
            state="normal" if self.editable else "readonly",
            style=f"{self.prefix}TCombobox",
        )
        self._release_wheel()
        return self.combo

    def _release_wheel(self) -> None:
        if not self.bind_class(COMBO_TAG):
            for sequence in self.bind_class("TCombobox"):
                if not any(name in sequence for name in WHEEL_EVENTS):
                    script = self.tk.call("bind", "TCombobox", sequence)
                    self.tk.call("bind", COMBO_TAG, sequence, script)

        tags = self.combo.bindtags()
        self.combo.bindtags([COMBO_TAG if tag == "TCombobox" else tag for tag in tags])


# Both are children of the frame and already built, the frame holds nothing else
def side_by_side(frame: ttk.Frame, first: ttk.Frame, second: ttk.Frame) -> None:
    needed = tkfont.nametofont("TkDefaultFont", root=frame).measure("0") * PAIR_WIDTH
    half = PAIR_GAP // 2
    frame.columnconfigure((0, 1), weight=1, uniform="pair")

    def arrange(width: int) -> None:
        if width >= needed:
            first.grid(row=0, column=0, columnspan=1, sticky="new", padx=(0, half))
            second.grid(row=0, column=1, columnspan=1, sticky="new", padx=(half, 0), pady=0)
        else:
            first.grid(row=0, column=0, columnspan=2, sticky="new", padx=0)
            second.grid(row=1, column=0, columnspan=2, sticky="new", padx=0, pady=(STACK_GAP, 0))

    arrange(frame.winfo_width())
    frame.bind("<Configure>", lambda event: arrange(event.width), add="+")


class ButtonRow(ttk.Frame):
    index: int
    label: LabelledEntry
    url: LabelledEntry

    # index counts from 0 as in the model, the captions count from 1
    def __init__(self, master: tk.Misc, index: int, **placing: Unpack[Placing]) -> None:
        super().__init__(master)
        self.index = index
        self.label = LabelledEntry(
            self, tr("Button {number} label", number=index + 1), limit=None, **placing
        )
        self.url = LabelledEntry(
            self, tr("Button {number} URL", number=index + 1), limit=None, **placing
        )
        self.configure(style=f"{self.label.prefix}TFrame")

    def build(self) -> None:
        self.label.build()
        self.url.build()

        if self.label.stacked:
            side_by_side(self, self.label, self.url)
        else:
            self.label.pack(fill="x")
            self.url.pack(fill="x", pady=(4, 0))
