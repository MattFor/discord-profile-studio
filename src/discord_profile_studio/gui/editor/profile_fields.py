import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import cast, override

from PIL import Image, ImageOps, ImageTk

from discord_profile_studio.core.color import to_int
from discord_profile_studio.core.exceptions import StorageError, ValidationError
from discord_profile_studio.core.language import tr
from discord_profile_studio.gui import files, theme
from discord_profile_studio.gui.components.accent_dialog import AccentDialog
from discord_profile_studio.gui.editor.fields import LabelledEntry, LabelledField
from discord_profile_studio.gui.tokens import Guard
from discord_profile_studio.storage import pictures

LINES = 5
SWATCH = 32
GAP = 8
THUMB = (112, 56)
KINDS = [
    (tr("Pictures"), ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp")),
    (tr("All files"), ("*",)),
]
NO_PICTURE = tr("No picture")
GONE = tr("The picture is gone, choose it again")
FIRST = "#5865F2"


# A field of several lines. The variable holds its text, as in the fields of one line
class LabelledText(LabelledField):
    text: tk.Text

    @override
    def build(self) -> None:
        super().build()
        self.variable.trace_add("write", lambda *_: self._follow())

        for event in ("<<ThemeChanged>>", "<Map>"):
            self.bind(event, lambda _: self._recolour(), add="+")

        self._recolour()

    @override
    def _control(self) -> ttk.Entry:
        box = ttk.Frame(self, style="Panel.Field.TFrame", padding=(9, 8))
        self.text = tk.Text(
            box,
            height=LINES,
            width=1,
            wrap="word",
            font="TkDefaultFont",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=1,
            pady=1,
        )
        self.text.pack(fill="both", expand=True)
        self.text.bind("<<Modified>>", lambda _: self._edited())
        self.text.bind("<FocusIn>", lambda _: box.state(["focus"]))
        self.text.bind("<FocusOut>", lambda _: box.state(["!focus"]))
        box.bind("<FocusIn>", lambda _: self.text.focus_set())
        # Tab leaves the field, as it leaves every other
        self.text.bind("<Tab>", lambda _: self._leave(self.text.tk_focusNext()))
        self.text.bind("<<PrevWindow>>", lambda _: self._leave(self.text.tk_focusPrev()))

        if self.tk.call("tk", "windowingsystem") != "aqua":
            self.text.bind("<Control-a>", lambda _: self._select_all())

        # Marked and placed like an entry, which is all that the base class does with it
        return cast("ttk.Entry", cast("object", box))

    def _edited(self) -> None:
        self.text.edit_modified(arg=False)
        text = self.text.get("1.0", "end-1c")

        if text != self.variable.get():
            self.variable.set(text)

    def _follow(self) -> None:
        text = self.variable.get()

        if text != self.text.get("1.0", "end-1c"):
            self.text.replace("1.0", "end-1c", text)

    def _select_all(self) -> str:
        self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    @staticmethod
    def _leave(target: tk.Misc | None) -> str:
        if target is not None:
            target.focus_set()

        return "break"

    def _recolour(self) -> None:
        c = theme.colours(self)
        self.text.configure(
            background=c["field"],
            foreground=c["text"],
            insertbackground=c["text"],
            selectbackground=c["accent"],
            selectforeground=c["accent_text"],
        )


# A colour as text, with its swatch and a dialog to pick it
class LabelledColour(LabelledEntry):
    swatch: tk.Frame

    def __init__(self, master: tk.Misc, label: str, guard: Guard) -> None:
        super().__init__(master, label, limit=None, stacked=True, surface="Panel")
        self.guard = guard

    @override
    def build(self) -> None:
        super().build()
        self.swatch = tk.Frame(self, width=SWATCH, height=SWATCH)
        self.swatch.grid(row=1, column=1, padx=(GAP, 0))
        button = ttk.Button(self, text=tr("Choose..."), style="Panel.TButton", command=self.choose)
        button.grid(row=1, column=2, sticky="ns", padx=(GAP, 0))
        self.note.grid(columnspan=3)
        self.note.grid_remove()
        self.variable.trace_add("write", lambda *_: self._show())
        self.bind("<<ThemeChanged>>", lambda _: self._show(), add="+")
        self._show()

    def choose(self) -> None:
        first = self.variable.get() if self._valid() else FIRST

        with self.guard():
            dialog = AccentDialog(self, first, "", self.variable.set, self.label, "")
            dialog.build()
            dialog.show()

    def _valid(self) -> bool:
        try:
            to_int(self.variable.get())
        except ValidationError:
            return False

        return True

    def _show(self) -> None:
        c = theme.colours(self)
        colour = f"#{self.variable.get().strip().removeprefix('#')}" if self._valid() else ""
        self.swatch.configure(
            background=colour or c["panel"],
            highlightthickness=1,
            highlightbackground=c["border"],
        )


# A kept picture, by its name in the store
class PictureField(ttk.Frame):
    thumb: ttk.Label
    remove_button: ttk.Button

    def __init__(self, master: tk.Misc, label: str, hint: str, guard: Guard) -> None:
        super().__init__(master, style="Panel.TFrame")
        self.label = label
        self.hint = hint
        self.guard = guard
        self.variable = tk.StringVar(self)
        self.notice = tk.StringVar(self)
        self.image: ImageTk.PhotoImage | None = None

    def build(self) -> None:
        self.columnconfigure(1, weight=1)
        caption = ttk.Label(self, text=self.label, style="Panel.TLabel")
        caption.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))
        self.thumb = ttk.Label(self, style="Panel.TLabel")
        self.thumb.grid(row=1, column=0, rowspan=2, sticky="w", padx=(0, 12))
        row = ttk.Frame(self, style="Panel.TFrame")
        row.grid(row=1, column=1, sticky="w")
        choose = ttk.Button(row, text=tr("Choose..."), style="Panel.TButton", command=self.choose)
        choose.pack(side="left")
        self.remove_button = ttk.Button(
            row, text=tr("Remove"), style="Panel.TButton", command=lambda: self.variable.set("")
        )
        self.remove_button.pack(side="left", padx=(GAP, 0))
        notice = ttk.Label(self, textvariable=self.notice, style="Panel.Muted.TLabel")
        notice.grid(row=2, column=1, sticky="w", pady=(4, 0))
        self.variable.trace_add("write", lambda *_: self._show())
        self._show()

    def choose(self) -> None:
        with self.guard():
            chosen = files.open_files(self, self.label, KINDS, several=False)

        if chosen:
            self.take(chosen[0])

    def take(self, path: Path) -> None:
        try:
            self.variable.set(pictures.keep(path))
        except (StorageError, OSError) as e:
            self.notice.set(str(e))

    def _show(self) -> None:
        name = self.variable.get()
        path = pictures.find(name)
        self.image = None
        text = GONE if name else self.hint

        if path is not None:
            try:
                with Image.open(path) as image:
                    text = f"{image.width} x {image.height}"
                    image.draft("RGB", THUMB)
                    small = ImageOps.contain(ImageOps.exif_transpose(image).convert("RGBA"), THUMB)
                    self.image = ImageTk.PhotoImage(small, master=self)
            except (OSError, Image.DecompressionBombError):
                text = GONE

        self.thumb.configure(image=self.image or "", text="" if self.image else NO_PICTURE)
        self.notice.set(text)
        self.remove_button.state(["!disabled" if name else "disabled"])
