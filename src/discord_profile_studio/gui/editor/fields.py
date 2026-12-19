import tkinter as tk
from collections.abc import Sequence
from tkinter import font as tkfont, ttk

LABEL_WIDTH = 20
# Pixels a note under the entry may never wrap narrower than
NOTE_MIN_WRAP = 120

# The TCombobox class bindings without the wheel, which then reaches the form around the field
COMBO_TAG = "FormCombobox"
WHEEL_EVENTS = ("MouseWheel", "TouchpadScroll", "Button-4", "Button-5")


class LabelledField(ttk.Frame):
    label: str
    variable: tk.StringVar
    problem: tk.StringVar
    entry: ttk.Entry
    note: ttk.Label
    stacked: bool

    # stacked puts the label on top
    def __init__(self, master: tk.Misc, label: str, *, stacked: bool = False) -> None:
        super().__init__(master)
        self.label = label
        self.stacked = stacked
        self.variable = tk.StringVar()
        # Shown under the entry while the value has a problem
        self.problem = tk.StringVar()

    def build(self) -> None:
        # Long names wrap inside the label column instead of being cut off
        wrap = tkfont.nametofont("TkDefaultFont", root=self).measure("0") * LABEL_WIDTH
        column = 0 if self.stacked else 1

        if self.stacked:
            ttk.Label(self, text=self.label).grid(row=0, column=0, sticky="w", pady=(0, 2))
        else:
            caption = ttk.Label(self, text=self.label, width=LABEL_WIDTH, wraplength=wrap)
            caption.grid(row=0, column=0, sticky="w")

        self.entry = self._control()
        self.entry.grid(row=int(self.stacked), column=column, sticky="ew")
        # width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
        self.note = ttk.Label(
            self, textvariable=self.problem, style="Error.TLabel", justify="left", width=1
        )
        self.columnconfigure(column, weight=1)
        offset = 0 if self.stacked else wrap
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
        return ttk.Entry(self, textvariable=self.variable)

    def _wrap(self, width: int) -> None:
        self.note.configure(wraplength=max(width, NOTE_MIN_WRAP))


class LabelledEntry(LabelledField):
    limit: int | None

    # limit None keeps every character, e.g. for long image URLs
    def __init__(
        self,
        master: tk.Misc,
        label: str,
        limit: int | None = 128,
        *,
        stacked: bool = False,
    ) -> None:
        super().__init__(master, label, stacked=stacked)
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
        stacked: bool = False,
    ) -> None:
        super().__init__(master, label, stacked=stacked)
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


class ButtonRow(ttk.Frame):
    index: int
    label: LabelledEntry
    url: LabelledEntry

    # index counts from 0 as in the model, the captions count from 1
    def __init__(self, master: tk.Misc, index: int) -> None:
        super().__init__(master)
        self.index = index
        self.label = LabelledEntry(self, f"Button {index + 1} label", limit=None)
        self.url = LabelledEntry(self, f"Button {index + 1} URL", limit=None)

    def build(self) -> None:
        self.label.build()
        self.label.pack(fill="x")
        self.url.build()
        self.url.pack(fill="x", pady=(4, 0))
