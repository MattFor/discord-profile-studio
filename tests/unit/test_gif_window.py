import json
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event as Flag
from typing import Any

import pytest
from download_gifs import Event
from PIL import Image

from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.gui import gif_window, motion
from discord_profile_studio.gui.gif_window import GifWindow
from discord_profile_studio.storage import gifs

pytestmark = pytest.mark.gui
COUNT = 23


def owl(path: Path) -> Path:
    first, second = (Image.new("RGB", (40, 20), colour) for colour in ("red", "blue"))
    first.save(path, save_all=True, append_images=[second], duration=30)
    return path


@pytest.fixture
def opened() -> list[str]:
    return []


@pytest.fixture
def listed(tmp_path: Path) -> Path:
    path = tmp_path / "list.json"
    dead = "https://cdn.discordapp.com/attachments/1/2/dead.gif?ex=1&is=1&hm=1"
    links = {
        f"https://a.b/owl-{i}": {"src": f"https://a.b/owl-{i}.gif", "order": i}
        for i in range(1, COUNT)
    }
    path.write_text(
        json.dumps({**links, "https://a.b/dead": {"src": dead, "order": 99}}), encoding="utf-8"
    )
    return path


@pytest.fixture
def window(
    root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: list[str]
) -> Iterator[GifWindow]:
    held = Settings(gif_folder=str(tmp_path / "saved"))
    monkeypatch.setattr(config, "load", lambda: held)
    monkeypatch.setattr(config, "save", lambda _: None)
    monkeypatch.setattr(gifs, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(gif_window, "cache_dir", lambda: tmp_path / "cache")
    file = owl(tmp_path / "owl.gif")
    monkeypatch.setattr("discord_profile_studio.storage.assets.AssetCache.fetch", lambda *_: file)
    window = GifWindow(root, opened.append)
    window.build()
    yield window

    if window.winfo_exists():
        window.close()


def pump(window: tk.Misc, done: Callable[[], object]) -> None:
    end = time.monotonic() + 5

    while not done() and time.monotonic() < end:
        window.update()
        time.sleep(0.01)

    assert done()


def choose(window: GifWindow, monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    monkeypatch.setattr(gif_window, "open_files", lambda *_, **__: [path])
    window.open_list()


def on(window: GifWindow) -> list[Any]:
    return [tile for tile in window.tiles if tile.winfo_manager()]


def test_an_empty_window_says_where_the_list_comes_from(window: GifWindow, opened: list[str]):
    assert not on(window)
    window.page_button.invoke()
    assert opened == [gif_window.HELP]
    assert window.save_all_button.instate(["disabled"])


def test_the_dead_links_come_last_and_the_pages_turn(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, listed: Path
):
    choose(window, monkeypatch, listed)
    assert window.report.get() == f"GIFs in the list: {COUNT}"
    assert len(on(window)) == gif_window.PAGE
    assert window.shown[0].name == "owl"
    assert window.shown[-1].name == "dead"

    window.next.invoke()
    assert window.place.get() == f"21 to {COUNT} of {COUNT}"
    assert len(on(window)) == COUNT - gif_window.PAGE
    assert str(on(window)[-1].cget("text")).endswith("Link expired")
    assert window.next.instate(["disabled"])


def test_the_search_finds_every_word(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, listed: Path
):
    choose(window, monkeypatch, listed)
    window.wanted.set("DEAD")
    pump(window, lambda: len(window.shown) == 1)
    on(window)[0].invoke()
    assert "after a day" in window.state_text.get()
    assert window.save_button.instate(["disabled"])


def test_a_picked_gif_plays_and_opens_its_page(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, listed: Path, opened: list[str]
):
    choose(window, monkeypatch, listed)
    on(window)[0].invoke()
    pump(window, lambda: window.play_job)
    first = window.play_job
    pump(window, lambda: window.play_job != first)
    window.page_button.invoke()
    assert opened == [f"https://a.b/owl-{COUNT - 1}"]


def test_a_saved_gif_plays_in_its_tile(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, listed: Path, tmp_path: Path
):
    motion.enable(on=True)
    (tmp_path / "saved").mkdir()
    choose(window, monkeypatch, listed)
    first, second = window.shown[:2]
    file = owl(tmp_path / f"saved/{first.stem}.gif")
    Image.new("RGB", (40, 20), "red").save(tmp_path / f"saved/{second.stem}.gif")
    window.deiconify()
    window.refresh()
    pump(window, lambda: len(window.reels) == 2)
    reel = window.reels[file]

    assert reel is not None
    # One picture has nothing to play
    assert [*window.reels.values()].count(None) == 1
    assert str(on(window)[0].cget("image")[0]) == str(reel.photo)
    seen = reel.at
    pump(window, lambda: reel.at != seen)

    window.next.invoke()
    assert window.reels == {}
    pump(window, lambda: window.turn_job is None)


def test_saving_all_skips_the_dead_ones_and_can_stop(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, listed: Path, tmp_path: Path
):
    where = tmp_path / "saved"
    where.mkdir()
    going = Flag()

    def save(wanted: Any, folder: Path, on_event: Callable[[Event], None], stop: Flag) -> None:
        assert len(wanted) == COUNT - 1
        assert folder == where
        owl(where / f"{wanted[0].stem}.gif")
        on_event(Event(1, len(wanted), wanted[0].source, "saved"))
        going.set()
        stop.wait(5)

    monkeypatch.setattr(gifs, "save", save)
    choose(window, monkeypatch, listed)
    window.save_all_button.invoke()
    pump(window, going.is_set)
    assert window.save_all_button.cget("text") == "Stop"

    window.save_all_button.invoke()
    pump(window, lambda: window.saving is None)
    assert window.report.get() == f"Saved in {where}: 1"
    assert window.save_all_button.cget("text") == "Save all"
    assert str(on(window)[0].cget("text")).endswith("Saved")


def test_a_wrong_file_leaves_a_message(
    window: GifWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    path = tmp_path / "notes.json"
    path.write_text("[]", encoding="utf-8")
    choose(window, monkeypatch, path)
    assert "notes.json" in window.report.get()
    assert not window.all
