import tkinter as tk
from tkinter import font as tkfont, ttk

LABEL_WIDTH = 20
# Pixels a note under the entry may never wrap narrower than
NOTE_MIN_WRAP = 120


class LabelledEntry(ttk.Frame):
    label: str
    limit: int | None
    variable: tk.StringVar
    problem: tk.StringVar
    entry: ttk.Entry
    note: ttk.Label
    stacked: bool

    # limit None keeps every character, e.g. for long image URLs; stacked puts the label on top
    def __init__(
        self,
        master: tk.Misc,
        label: str,
        limit: int | None = 128,
        *,
        stacked: bool = False,
    ) -> None:
        super().__init__(master)
        self.label = label
        self.limit = limit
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

        self.entry = ttk.Entry(self, textvariable=self.variable)
        self.entry.grid(row=int(self.stacked), column=column, sticky="ew")
        # width=1: a wrapping label must not ask for width, or wrapping and layout chase each other
        self.note = ttk.Label(
            self, textvariable=self.problem, style="Error.TLabel", justify="left", width=1
        )
        self.columnconfigure(column, weight=1)
        self.variable.trace_add("write", self._clip)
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

    def _wrap(self, width: int) -> None:
        self.note.configure(wraplength=max(width, NOTE_MIN_WRAP))

    def _clip(self, *_: object) -> None:
        value = self.variable.get()

        if self.limit is not None and len(value) > self.limit:
            self.variable.set(value[: self.limit])


class LabelledCombo(ttk.Frame):
    def __init__(self, master: tk.Misc, label: str, values: list[str]) -> None:
        super().__init__(master)
        self.label = label
        self.values = values
        self.variable = tk.StringVar()

    def build(self) -> None:
        raise NotImplementedError


class ButtonRow(ttk.Frame):
    def __init__(self, master: tk.Misc, index: int) -> None:
        super().__init__(master)
        self.index = index
        self.label = tk.StringVar()
        self.url = tk.StringVar()

    def build(self) -> None:
        raise NotImplementedError
