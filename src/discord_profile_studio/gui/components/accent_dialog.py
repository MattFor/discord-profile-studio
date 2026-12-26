import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components.color_picker import WIDTH, ColorPicker
from discord_profile_studio.gui.components.prompt import attach, centre

NOTE = tr("The main button, the open item and the focused field use this colour.")


# The window changes at once, so the dialog only has to be closed. Without a default there is
# nothing to go back to
class AccentDialog(tk.Toplevel):
    picker: ColorPicker

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        parent: tk.Misc,
        chosen: str,
        default: str,
        on_change: Callable[[str], None],
        title: str = tr("Accent colour"),
        note: str = NOTE,
    ) -> None:
        super().__init__(parent)
        self.withdraw()
        self.owner = parent.winfo_toplevel()
        self.chosen = chosen
        self.default = default
        self.on_change = on_change
        self.note = note
        self.title(title)

    def build(self) -> None:
        self.resizable(width=False, height=False)
        attach(self, self.owner)

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        if self.note:
            ttk.Label(body, text=self.note, wraplength=WIDTH).pack(anchor="w")

        self.picker = ColorPicker(body, (self.chosen or self.default).upper())
        self.picker.build()
        self.picker.pack(pady=(12, 16))
        self.picker.value.trace_add("write", lambda *_: self.on_change(self.picker.value.get()))

        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        done = ttk.Button(buttons, text=tr("Done"), style="Accent.TButton", command=self.destroy)
        done.pack(side="right")

        if self.default:
            reset = ttk.Button(buttons, text=tr("Use default"), command=self.reset)
            reset.pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _: self.destroy())
        self.bind("<Escape>", lambda _: self.destroy())

    def reset(self) -> None:
        self.picker.value.set(self.default.upper())

    # Modal until it is closed
    def show(self) -> None:
        self.update_idletasks()
        self.geometry("+{}+{}".format(*centre(self, self.owner)))
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        self.picker.field.focus_set()
        self.wait_window()
