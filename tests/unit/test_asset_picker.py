import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from tkinter import ttk

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.editor import asset_picker
from discord_profile_studio.gui.editor.asset_picker import CHANGED, EMPTY, LOADING, AssetPicker
from discord_profile_studio.models.presence import Asset

pytestmark = pytest.mark.gui

CLIENT = "123456789012345678"
OTHER = "876543210987654321"


class FakeListing:
    def __init__(self) -> None:
        self.result: dict[str, str] | str | Exception = {"logo": "1", "cover art": "2"}
        self.calls: list[str] = []
        self.threads: list[threading.Thread] = []
        self.gate: threading.Event = threading.Event()
        self.gate.set()

    def forget(self) -> None:
        self.calls.append("forget")

    def list(self, client_id: str) -> dict[str, str] | str:
        self.calls.append(client_id)
        self.threads.append(threading.current_thread())
        result = self.result
        self.gate.wait(5)

        if isinstance(result, Exception):
            raise result

        return result


@pytest.fixture(autouse=True)
def listing(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeListing]:
    fake = FakeListing()
    monkeypatch.setattr(asset_picker, "application_assets", fake.list)
    monkeypatch.setattr(asset_picker, "forget_assets", fake.forget)
    yield fake
    fake.gate.set()


@pytest.fixture
def client(root: tk.Tk) -> tk.StringVar:
    return tk.StringVar(root, CLIENT)


@pytest.fixture
def picker(root: tk.Tk, client: tk.StringVar) -> AssetPicker:
    widget = AssetPicker(root, "Large image", client.get)
    widget.build()
    widget.pack(fill="x")
    return widget


def wait(root: tk.Tk, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5

    while not condition():
        assert time.monotonic() < deadline, "the names never finished loading"
        root.update()
        time.sleep(0.01)


def browse(root: tk.Tk, picker: AssetPicker) -> None:
    picker.load_button.invoke()
    wait(root, lambda: picker.notice.get() != LOADING)


def drain(root: tk.Tk, listing: FakeListing) -> None:
    listing.gate.set()

    for thread in listing.threads:
        thread.join(5)

    deadline = time.monotonic() + 0.2

    while time.monotonic() < deadline:
        root.update()
        time.sleep(0.01)


def names(picker: AssetPicker) -> list[str]:
    return list(picker.key.combo.cget("values"))


def test_loaded_values_come_back_unchanged(picker: AssetPicker):
    asset = Asset(key="https://example.com/" + "a" * 300, text=" " + "b" * 200, url="c" * 300)

    picker.load(asset)

    assert picker.value() == asset


def test_loading_names_lists_them_sorted_and_keeps_the_typed_key(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    picker.key.variable.set("typed")

    browse(root, picker)

    assert names(picker) == ["cover art", "logo"]
    assert picker.value() == Asset(key="typed")
    assert picker.notice.get() == "Image names loaded: 2"
    assert listing.threads[0] is not threading.current_thread()


@pytest.mark.parametrize(
    ("result", "calls"), [({"logo": "1"}, 1), ("not found", 0), (RuntimeError("down"), 0)]
)
def test_only_loaded_names_are_announced(
    root: tk.Tk,
    picker: AssetPicker,
    listing: FakeListing,
    result: dict[str, str] | str | Exception,
    calls: int,
):
    listed: list[None] = []
    picker.on_listed = lambda: listed.append(None)
    listing.result = result

    browse(root, picker)

    assert len(listed) == calls


def test_loading_names_changes_no_field_variable(root: tk.Tk, picker: AssetPicker):
    changes: list[str] = []

    for field in (picker.key, picker.text, picker.url):
        field.variable.trace_add("write", lambda name, *_: changes.append(name))

    browse(root, picker)

    assert not changes


def test_choosing_a_loaded_name_sets_the_key(root: tk.Tk, picker: AssetPicker):
    browse(root, picker)

    picker.key.combo.current(0)

    assert picker.value().key == "cover art"


def test_every_load_forgets_the_kept_listing_first(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    browse(root, picker)
    listing.result = {"new": "3"}
    browse(root, picker)

    assert listing.calls == ["forget", CLIENT, "forget", CLIENT]
    assert names(picker) == ["new"]


def test_an_application_without_images_says_so(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    listing.result = {}

    browse(root, picker)

    assert not names(picker)
    assert picker.notice.get() == EMPTY


@pytest.mark.parametrize(
    ("failure", "shown"),
    [
        ("Discord is down", "Discord is down"),
        (RuntimeError("secret"), "Unexpected error: RuntimeError"),
    ],
)
def test_a_failed_load_is_shown_and_keeps_the_typed_key(
    root: tk.Tk,
    picker: AssetPicker,
    listing: FakeListing,
    failure: str | Exception,
    shown: str,
):
    listing.result = failure
    picker.key.variable.set("typed")

    browse(root, picker)

    assert picker.notice.get() == shown
    assert picker.notice_label.cget("style") == "Panel.Error.TLabel"
    assert picker.notice_label.winfo_manager() == "grid"
    assert picker.value().key == "typed"
    assert picker.load_button.instate(["!disabled"])


@pytest.mark.parametrize("client_id", ["", "123", "not a number"])
def test_an_invalid_client_id_sends_nothing(
    picker: AssetPicker, client: tk.StringVar, listing: FakeListing, client_id: str
):
    client.set(client_id)

    picker.load_button.invoke()

    assert not listing.calls
    assert picker.notice.get().startswith("Client ID: ")
    assert picker.load_button.instate(["!disabled"])


def test_the_button_is_disabled_while_names_load(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    listing.gate.clear()
    picker.load_button.invoke()
    during = picker.load_button.instate(["disabled"]), picker.notice.get()

    listing.gate.set()
    wait(root, lambda: picker.notice.get() != LOADING)

    assert during == (True, LOADING)
    assert picker.load_button.instate(["!disabled"])


def test_names_are_dropped_when_the_client_id_changed_meanwhile(
    root: tk.Tk, picker: AssetPicker, client: tk.StringVar, listing: FakeListing
):
    listing.gate.clear()
    picker.load_button.invoke()
    client.set(OTHER)

    listing.gate.set()
    wait(root, lambda: picker.notice.get() != LOADING)

    assert not names(picker)
    assert picker.notice.get() == CHANGED


@pytest.mark.parametrize("result", [{"logo": "1"}, "Discord is down"])
def test_a_late_result_does_not_reach_the_next_loaded_asset(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing, result: dict[str, str] | str
):
    listing.result = result
    listing.gate.clear()
    picker.load_button.invoke()
    wait(root, lambda: bool(listing.threads))

    picker.load(Asset(key="next"))
    drain(root, listing)

    assert picker.value() == Asset(key="next")
    assert not names(picker)
    assert picker.notice.get() == ""
    assert picker.load_button.instate(["!disabled"])


def test_only_the_newest_load_fills_the_list(
    root: tk.Tk, picker: AssetPicker, client: tk.StringVar, listing: FakeListing
):
    listing.gate.clear()
    picker.load_button.invoke()
    wait(root, lambda: len(listing.threads) == 1)
    client.set(OTHER)
    picker.reset()
    listing.result = {"other": "9"}
    picker.load_button.invoke()
    wait(root, lambda: len(listing.threads) == 2)

    drain(root, listing)

    assert names(picker) == ["other"]


def test_loading_another_asset_drops_the_listed_names(root: tk.Tk, picker: AssetPicker):
    browse(root, picker)

    picker.load(Asset())

    assert not names(picker)
    assert not picker.notice_label.winfo_manager()


def test_a_picker_destroyed_while_loading_is_left_alone(
    root: tk.Tk,
    picker: AssetPicker,
    listing: FakeListing,
    monkeypatch: pytest.MonkeyPatch,
):
    errors: list[object] = []
    monkeypatch.setattr(root, "report_callback_exception", lambda *error: errors.append(error))
    listing.gate.clear()
    picker.load_button.invoke()
    wait(root, lambda: bool(listing.threads))

    picker.destroy()
    drain(root, listing)

    assert not errors


@pytest.mark.parametrize("name", ["key", "text", "url"])
def test_each_field_is_marked_on_its_own(picker: AssetPicker, name: str):
    fields = {
        "key": picker.key,
        "text": picker.text,
        "url": picker.url,
    }

    fields[name].mark("too long")

    assert [each for each, field in fields.items() if field.problem.get()] == [name]
    assert fields[name].entry.instate(["invalid"])


def test_a_long_notice_wraps_under_the_entry(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    root.deiconify()
    root.geometry("420x400")
    listing.result = "could not list the art assets " * 6
    browse(root, picker)
    root.update()

    notice, entry = picker.notice_label, picker.key.entry

    assert abs(notice.winfo_rootx() - entry.winfo_rootx()) <= 4
    assert notice.winfo_rooty() >= entry.winfo_rooty() + entry.winfo_height()
    assert notice.winfo_height() >= 2 * entry.winfo_height()
    assert notice.winfo_rootx() + notice.winfo_width() <= root.winfo_rootx() + root.winfo_width()


def test_short_captions_keep_the_full_field_names(picker: AssetPicker):
    fields = (picker.key, picker.text, picker.url)

    assert [field.caption.cget("text") for field in fields] == [
        "Large image",
        "Text on hover",
        "Link",
    ]
    assert [field.label for field in fields] == [
        "Large image",
        "Large image text",
        "Large image link",
    ]


def test_the_button_stays_level_with_the_entry_when_a_problem_shows(
    root: tk.Tk, picker: AssetPicker
):
    theme.apply(root, "dark")
    root.deiconify()
    root.geometry("420x400")
    picker.key.mark("this image name is too long " * 6)
    root.update()

    button, entry, note = picker.load_button, picker.key.entry, picker.key.note

    assert button.winfo_rooty() == entry.winfo_rooty()
    assert button.winfo_height() == entry.winfo_height()
    assert note.winfo_width() == picker.key.winfo_width()
    assert note.winfo_height() > entry.winfo_height()


def test_the_notice_wraps_as_soon_as_its_whole_text_no_longer_fits(
    root: tk.Tk, picker: AssetPicker, listing: FakeListing
):
    theme.apply(root, "dark")
    root.deiconify()
    listing.result = "Discord could not list the images of this application right now"
    browse(root, picker)
    text, style = picker.notice.get(), picker.notice_label.cget("style")
    needed = ttk.Label(root, text=text, style=style).winfo_reqwidth()
    heights: list[int] = []

    for spare in (0, -1):
        root.geometry(f"{needed + spare}x400")
        root.update()
        assert picker.notice_label.winfo_width() == needed + spare
        heights.append(picker.notice_label.winfo_height())

    assert heights[1] > heights[0]
