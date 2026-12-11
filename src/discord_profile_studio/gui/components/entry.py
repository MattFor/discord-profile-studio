from tkinter import ttk


def select_all(entry: ttk.Entry) -> str:
    entry.selection_range(0, "end")
    entry.icursor("end")
    return "break"


# Tk on X11 and Windows moves to the line start on Ctrl+A, users expect select all;
# Command-A on macOS already selects all
def bind_select_all(entry: ttk.Entry) -> None:
    if entry.tk.call("tk", "windowingsystem") != "aqua":
        entry.bind("<Control-a>", lambda _: select_all(entry))
