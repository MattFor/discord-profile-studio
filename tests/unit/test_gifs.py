import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event as Flag

import pytest
from PIL import Image, ImageOps

from discord_profile_studio.core import config
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.storage import gifs
from discord_profile_studio.storage.assets import AssetCache
from discord_profile_studio.storage.gifs import Gif

TENOR = "https://media.tenor.com/abc-1AAAPo/night-owl.mp4"


def attachment(days: int) -> str:
    until = int((datetime.now(UTC) + timedelta(days=days)).timestamp())
    return f"https://cdn.discordapp.com/attachments/1/2/owl.gif?ex={until:x}&is=1&hm=2"


@pytest.fixture
def listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(gifs, "data_dir", lambda: tmp_path / "data")
    path = tmp_path / "list.json"
    path.write_text(
        json.dumps(
            {
                "https://tenor.com/view/night-owl-gif-123": {"src": TENOR, "order": 1},
                "https://cdn.discordapp.com/attachments/1/2/owl.gif": {
                    "src": attachment(-1),
                    "order": 2,
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def small(image: Image.Image) -> Image.Image:
    return ImageOps.contain(image, (30, 30))


def moving(path: Path, count: int = 3) -> Path:
    first, *rest = [Image.new("RGB", (60, 30), (i * 40, 0, 0)) for i in range(count)]
    first.save(path, save_all=True, append_images=rest, duration=50)
    return path


def test_a_list_stays_in_the_studio_with_the_newest_first(listed: Path):
    assert gifs.load() == []

    kept = gifs.keep(listed)
    listed.unlink()
    assert gifs.load() == kept
    assert [gif.order for gif in kept] == [2, 1]
    assert [gif.name for gif in kept] == ["owl", "night owl"]
    assert [gif.expired for gif in kept] == [True, False]


@pytest.mark.parametrize("text", ["{}", "[1", '{"a": 3}', '"text"'])
def test_a_file_that_is_no_list_takes_the_place_of_nothing(listed: Path, text: str):
    kept = gifs.keep(listed)
    listed.write_text(text, encoding="utf-8")

    with pytest.raises(StorageError):
        gifs.keep(listed)

    assert gifs.load() == kept


@pytest.mark.parametrize(
    ("source", "small", "large"),
    [
        (
            TENOR,
            "https://media.tenor.com/abc-1AAAAM/night-owl.gif",
            "https://media.tenor.com/abc-1AAAAd/night-owl.gif",
        ),
        (
            "https://images-ext-1.discordapp.net/external/x/https/a.b/c.mp4",
            (
                "https://images-ext-1.discordapp.net/external/x/https/a.b/c.mp4"
                "?format=webp&width=300&height=300"
            ),
            None,
        ),
        ("https://a.b/c.gif?x=1", "https://a.b/c.gif?x=1", "https://a.b/c.gif?x=1"),
        ("https://media.tenor.co/videos/a1/mp4", None, None),
    ],
)
def test_the_picture_of_a_link(source: str, small: str | None, large: str | None):
    gif = Gif("https://a.b/view", source, "000001_c")
    assert gifs.picture(gif, large=False) == small
    assert gifs.picture(gif, large=True) == large


def test_the_frames_fit_and_keep_their_time(tmp_path: Path):
    found = list(gifs.frames(moving(tmp_path / "a.gif"), small))
    assert [(frame.size, stays) for frame, stays in found] == [((30, 15), 50)] * 3


def test_a_huge_picture_is_not_decoded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(gifs, "MAX_PIXELS", 100)

    with pytest.raises(StorageError, match="more than 100 pixels"):
        list(gifs.frames(moving(tmp_path / "a.gif"), small))


def test_a_saved_file_plays_without_a_download(tmp_path: Path):
    file = moving(tmp_path / "000001_owl.gif")
    gif = Gif("https://a.b", attachment(-1), "000001_owl")
    assert gifs.playable(gif, file, AssetCache(tmp_path / "cache"), 300) == file


def test_a_video_needs_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    video = tmp_path / "000001_owl.mp4"
    video.write_bytes(b"video")
    monkeypatch.setattr(gifs, "have_ffmpeg", lambda: False)

    with pytest.raises(StorageError, match="ffmpeg"):
        gifs.playable(
            Gif("https://a.b", "https://a.b/c.mp4", "000001_owl"),
            video,
            AssetCache(tmp_path / "cache"),
            300,
        )


def test_the_folder_of_the_settings_holds_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(config, "load", Settings)
    assert gifs.folder().name == "discord-gifs"
    monkeypatch.setattr(config, "load", lambda: Settings(gif_folder=str(tmp_path)))
    assert gifs.folder() == tmp_path

    (tmp_path / "000001_owl.gif").touch()
    assert gifs.saved(tmp_path) == {"000001_owl": tmp_path / "000001_owl.gif"}
    assert gifs.saved(tmp_path / "none") == {}


def test_a_stopped_run_saves_nothing(tmp_path: Path):
    stop = Flag()
    stop.set()
    where = tmp_path / "saved"
    gifs.save([Gif("https://a.b", TENOR, "000001_owl")], where, lambda _: None, stop)
    assert gifs.saved(where) == {}
