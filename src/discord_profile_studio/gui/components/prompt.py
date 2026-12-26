import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.gui.components.entry import bind_select_all, select_all
from discord_profile_studio.gui.components.status_bar import sentence

ENTRY_WIDTH = 40
WRAP = 420

# Returns what is wrong with the text, None when it is fine
type Check = Callable[[str], str | None]


# A themed stand-in for simpledialog.askstring, which builds plain tk widgets
class TextPrompt(tk.Toplevel):
    entry: ttk.Entry
    problem: ttk.Label

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        prompt: str,
        initial: str = "",
        check: Check | None = None,
    ) -> None:
        super().__init__(parent)
        self.withdraw()
        self.owner = parent.winfo_toplevel()
        self.prompt = prompt
        self.value = tk.StringVar(value=initial)
        self.check: Check | None = check
        self.secret = False
        self.result: str | None = None
        self.title(title)

    def build(self) -> None:
        self.resizable(width=False, height=False)
        attach(self, self.owner)

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text=self.prompt, wraplength=WRAP).pack(anchor="w")
        self.entry = ttk.Entry(
            body,
            textvariable=self.value,
            width=ENTRY_WIDTH,
            show="\N{BULLET}" if self.secret else "",
        )
        self.entry.pack(fill="x", pady=(6, 2))
        self.problem = ttk.Label(body, style="Error.TLabel")
        self.problem.pack(anchor="w")

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="OK", style="Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(buttons, text=tr("Cancel"), command=self.cancel).pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _: self.ok())
        self.bind("<KP_Enter>", lambda _: self.ok())
        self.bind("<Escape>", lambda _: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.value.trace_add("write", lambda *_: self._clear_problem())

        bind_select_all(self.entry)
        select_all(self.entry)

    # Modal until OK or Cancel, None when cancelled
    def show(self) -> str | None:
        self.update_idletasks()
        self.geometry("+{}+{}".format(*centre(self, self.owner)))
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        self.entry.focus_set()
        self.wait_window()
        return self.result

    def ok(self) -> None:
        # A passphrase can start or end with a space
        text = self.value.get() if self.secret else self.value.get().strip()
        problem = self.check(text) if self.check is not None else None

        if problem:
            self.problem.configure(text=sentence(problem))
            self.entry.state(["invalid"])
            self.entry.focus_set()
            return

        self.result = text
        self.destroy()

    def cancel(self) -> None:
        self.result = None
        self.destroy()

    def _clear_problem(self) -> None:
        self.problem.configure(text="")
        self.entry.state(["!invalid"])


# Windows keeps a dialog hidden with its window, and show() would wait for it for ever
def attach(dialog: tk.Toplevel, owner: tk.Tk | tk.Toplevel) -> None:
    if owner.winfo_viewable():
        dialog.transient(owner)


# Over the window that opens the dialog, or on the screen while that is hidden
def centre(dialog: tk.Toplevel, owner: tk.Misc) -> tuple[int, int]:
    width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()

    if not owner.winfo_viewable():
        return (owner.winfo_screenwidth() - width) // 2, (owner.winfo_screenheight() - height) // 3

    x = owner.winfo_rootx() + (owner.winfo_width() - width) // 2
    y = owner.winfo_rooty() + (owner.winfo_height() - height) // 3
    return max(0, x), max(0, y)


def ask_text(
    parent: tk.Misc,
    title: str,
    prompt: str,
    initial: str = "",
    check: Check | None = None,
) -> str | None:
    dialog = TextPrompt(parent, title, prompt, initial, check)
    dialog.build()
    return dialog.show()


# The text is never shown, and comes back as it was typed
def ask_secret(parent: tk.Misc, title: str, prompt: str) -> str | None:
    dialog = TextPrompt(parent, title, prompt)
    dialog.secret = True
    dialog.build()
    return dialog.show()
