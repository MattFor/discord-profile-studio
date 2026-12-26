from pathlib import Path

import pytest
from PIL import Image

from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.storage import pictures


def test_a_kept_picture_outlives_its_file(picture: Path, kept_pictures: Path):
    data = picture.read_bytes()
    name = pictures.keep(picture)
    picture.unlink()

    found = pictures.find(name)
    assert found == kept_pictures / name
    assert (kept_pictures / name).read_bytes() == data
    assert name.endswith(".png")


def test_the_same_picture_is_kept_once(picture: Path, kept_pictures: Path):
    assert pictures.keep(picture) == pictures.keep(picture)
    assert len(list(kept_pictures.iterdir())) == 1


# The ending comes from the content, a wrong one would make Discord refuse the file
def test_the_ending_follows_the_content(picture: Path):
    wrong = picture.with_suffix(".gif")
    picture.rename(wrong)

    assert pictures.keep(wrong).endswith(".png")


def test_other_files_are_refused(tmp_path: Path, kept_pictures: Path):
    text = tmp_path / "notes.png"
    text.write_text("not a picture")
    drawing = tmp_path / "drawing.bmp"
    Image.new("RGB", (8, 8)).save(drawing)

    for path in (text, drawing, tmp_path / "missing.png", tmp_path):
        with pytest.raises(StorageError, match=path.name):
            pictures.keep(path)

    assert not kept_pictures.exists()


def test_a_huge_file_is_refused(picture: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(pictures, "MAX_BYTES", 10)

    with pytest.raises(StorageError, match="larger than"):
        pictures.keep(picture)


# An imported file can hold any name
@pytest.mark.parametrize("name", ["", "missing.png", "../me.png", ".", ".."])
def test_a_name_never_leads_out_of_the_folder(picture: Path, name: str):
    pictures.keep(picture)
    assert (picture.parent / "data" / "pictures" / "../../me.png").is_file()

    assert pictures.find(name) is None
    assert pictures.find(str(picture)) is None
