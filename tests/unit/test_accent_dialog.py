import tkinter as tk

import pytest

from discord_profile_studio.gui.components.accent_dialog import AccentDialog

pytestmark = pytest.mark.gui


@pytest.fixture
def seen() -> list[str]:
    return []


def opened(root: tk.Tk, chosen: str, seen: list[str]) -> AccentDialog:
    dialog = AccentDialog(root, chosen, "#5865f2", seen.append)
    dialog.build()
    return dialog


@pytest.mark.parametrize(("chosen", "shown"), [("", "#5865F2"), ("#c2410c", "#C2410C")])
def test_it_opens_on_the_colour_in_use(root: tk.Tk, seen: list[str], chosen: str, shown: str):
    dialog = opened(root, chosen, seen)

    assert dialog.picker.value.get() == shown
    assert dialog.picker.swatch.cget("bg") == shown
    assert seen == []


def test_a_picked_colour_is_used_at_once(
    root: tk.Tk, seen: list[str], monkeypatch: pytest.MonkeyPatch
):
    dialog = opened(root, "", seen)
    monkeypatch.setattr("tkinter.colorchooser.askcolor", lambda **_: ((194, 65, 12), "#c2410c"))

    dialog.picker.button.invoke()

    assert seen == ["#C2410C"]


def test_the_default_comes_back(root: tk.Tk, seen: list[str]):
    dialog = opened(root, "#c2410c", seen)

    dialog.reset()

    assert seen == ["#5865F2"]


def test_it_closes_with_the_escape_key_and_keeps_the_colour(root: tk.Tk, seen: list[str]):
    root.deiconify()
    dialog = opened(root, "#c2410c", seen)

    # Again until it works, a key pressed before the dialog has the focus is lost
    def press() -> None:
        if dialog.winfo_exists():
            root.after(50, press)
            dialog.focus_force()
            dialog.event_generate("<Escape>")

    root.after(50, press)

    dialog.show()

    assert not dialog.winfo_exists()
    assert seen == []
