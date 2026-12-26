import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.gui import files

pytestmark = [
    pytest.mark.gui,
    pytest.mark.skipif("sys.platform != 'linux'", reason="only Linux has a portal"),
]
KINDS = [("Favourites", ("*.json", "*.crp")), ("All files", ("*",))]


class FakePortal:
    def __init__(self) -> None:
        self.answer: list[Path] | Exception = [Path("/home/user/a b.json")]
        self.asked: list[tuple[str, str, str, dict[str, Any]]] = []
        self.gate = threading.Event()
        self.gate.set()

    def choose(self, method: str, parent: str, title: str, options: dict[str, Any]) -> list[Path]:
        self.asked.append((method, parent, title, options))
        self.gate.wait(10)

        if isinstance(self.answer, Exception):
            raise self.answer

        return self.answer


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch, root: tk.Tk) -> FakePortal:
    fake = FakePortal()
    monkeypatch.setattr(files, "DESKTOP", True)
    monkeypatch.setattr("discord_profile_studio.system.portal.choose", fake.choose)
    root.deiconify()
    root.update()
    return fake


def test_the_dialog_of_the_desktop_opens_files(root: tk.Tk, portal: FakePortal):
    assert files.open_files(root, "Import", KINDS) == [Path("/home/user/a b.json")]

    ((method, parent, title, options),) = portal.asked
    assert (method, title) == ("OpenFile", "Import")
    assert int(parent.removeprefix("x11:"), 16) != root.winfo_id()
    assert options == {
        "multiple": ("b", True),
        "filters": (
            "a(sa(us))",
            [("Favourites", [(0, "*.json"), (0, "*.crp")]), ("All files", [(0, "*")])],
        ),
    }


def test_the_dialog_of_the_desktop_saves_a_file(root: tk.Tk, portal: FakePortal):
    assert files.save_file(root, "Export", "side b.json", KINDS) == Path("/home/user/a b.json")
    assert portal.asked[0][0] == "SaveFile"
    assert portal.asked[0][3]["current_name"] == ("s", "side b.json")


def test_the_dialog_of_the_desktop_finds_a_folder(root: tk.Tk, portal: FakePortal):
    assert files.folder(root, "Folder") == Path("/home/user/a b.json")
    assert portal.asked[0][3] == {"directory": ("b", True)}


def test_a_cancelled_dialog_of_the_desktop_gives_nothing(
    root: tk.Tk, portal: FakePortal, mocker: MockerFixture
):
    stock = mocker.patch.object(filedialog, "askopenfilenames")
    portal.answer = []

    assert files.open_files(root, "Import", KINDS) == []
    assert files.save_file(root, "Export", "a.json", KINDS) is None
    stock.assert_not_called()


def test_without_a_portal_the_dialog_of_tk_opens(
    root: tk.Tk, portal: FakePortal, mocker: MockerFixture
):
    portal.answer = KeyError("DBUS_SESSION_BUS_ADDRESS")
    mocker.patch.object(filedialog, "askopenfilenames", return_value=("/a.json", "/b"))
    mocker.patch.object(filedialog, "askopenfilename", return_value="/a.json")
    save = mocker.patch.object(filedialog, "asksaveasfilename", return_value="")
    mocker.patch.object(filedialog, "askdirectory", return_value=())

    assert files.open_files(root, "Import", KINDS) == [
        Path("/a.json"),
        Path("/b"),
    ]
    assert files.open_files(root, "Import", KINDS, several=False) == [Path("/a.json")]
    assert files.save_file(root, "Export", "a.json", KINDS) is None
    assert files.folder(root, "Folder") is None
    assert save.call_args.kwargs["defaultextension"] == ".json"


def test_the_window_draws_but_takes_no_input_behind_the_dialog(root: tk.Tk, portal: FakePortal):
    entry = tk.Entry(root)
    entry.pack()
    entry.focus_force()
    root.update()
    portal.gate.clear()
    state = SimpleNamespace(busy=False, typed="", drawn=False)

    def during() -> None:
        state.busy = bool(root.tk.getboolean(root.tk.call("tk", "busy", "status", root)))
        focus = root.focus_get()
        assert focus is not None
        focus.event_generate("<Key-a>")
        state.typed = entry.get()
        state.drawn = True
        portal.gate.set()

    root.after(200, during)
    files.open_files(root, "Import", KINDS)

    assert state == SimpleNamespace(busy=True, typed="", drawn=True)
    assert not root.tk.getboolean(root.tk.call("tk", "busy", "status", root))
    assert root.focus_get() is entry


def test_a_window_that_closes_ends_the_wait(root: tk.Tk, portal: FakePortal):
    window = tk.Toplevel(root)
    window.update()
    portal.gate.clear()
    root.after(200, window.destroy)

    assert files.open_files(window, "Import", KINDS) == []
    portal.gate.set()
