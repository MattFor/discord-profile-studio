import sys
from pathlib import Path

import pytest

from discord_profile_studio.core import paths

KEPT = (
    paths.settings_file,
    paths.window_file,
    paths.favourites_file,
    paths.pictures_dir,
    paths.token_file,
    paths.cache_dir,
    paths.log_file,
)


@pytest.fixture
def program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "dps"))
    return tmp_path


def test_a_portable_studio_keeps_everything_in_its_folder(program: Path):
    installed = paths.runtime_dir()
    (program / "data").mkdir()

    assert all((program / "data") in kept().parents for kept in KEPT)
    # Its locks are its own, and stay on the computer
    assert paths.runtime_dir().parent == installed.parent
    assert paths.runtime_dir() != installed


def test_an_installed_studio_uses_the_folders_of_the_user(program: Path):
    assert not any(program in kept().parents for kept in KEPT)


def test_a_folder_beside_python_is_no_portable_studio(
    program: Path, monkeypatch: pytest.MonkeyPatch
):
    (program / "data").mkdir()
    monkeypatch.setattr(sys, "frozen", False)

    assert paths.portable_dir() is None
