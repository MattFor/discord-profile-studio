import json
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import favourites as favourites_cli, profile as profile_cli
from discord_profile_studio.models import Favourite, Profile
from discord_profile_studio.storage import pictures
from discord_profile_studio.storage.repository import FavouriteRepository


@pytest.fixture(autouse=True)
def repository(store: Path, monkeypatch: pytest.MonkeyPatch) -> FavouriteRepository:
    monkeypatch.setattr(favourites_cli, "favourites_file", lambda: store)
    return FavouriteRepository(store)


def dps(*args: str) -> Result:
    return CliRunner().invoke(app, ["profile", *args])


def test_set_fills_a_new_favourite_and_show_prints_what_to_paste(
    repository: FavouriteRepository, picture: Path
):
    result = dps(
        *("set", "Night Owl", "--display-name", "Owl", "--pronouns", "they/them"),
        *("--about", "One\nTwo", "--avatar", str(picture), "--primary-colour", "#2F6F5E"),
    )
    assert result.exit_code == 0, result.output

    name = pictures.keep(picture)
    stored = repository.get("Night Owl").profile
    assert stored == Profile("Owl", "they/them", "One\nTwo", "", name, primary_color="#2F6F5E")

    shown = json.loads(dps("show", "Night Owl", "--json").output)
    assert shown == {
        "display_name": "Owl",
        "pronouns": "they/them",
        "avatar": str(pictures.find(name)),
        "primary_color": "#2F6F5E",
        "about": "One\nTwo",
    }
    assert "Theme primary" in dps("show", "Night Owl").output


def test_set_keeps_what_is_left_out_and_removes_what_is_empty(
    repository: FavouriteRepository, favourite: Favourite, picture: Path
):
    favourite.profile = Profile("Owl", "they/them", avatar=pictures.keep(picture))
    repository.add(favourite)

    assert dps("set", "Coding", "--pronouns", "", "--avatar", "").exit_code == 0

    changed = repository.get("Coding")
    assert changed.profile == Profile("Owl")
    assert changed.presence == favourite.presence


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (("--display-name", "x" * 33), "Display name: use at most 32 characters"),
        (("--accent-colour", "teal"), "Theme accent: write a colour as #RRGGBB"),
        (("--avatar", "/missing.png"), "missing.png is not a PNG"),
    ],
)
def test_set_saves_nothing_with_a_wrong_value(
    repository: FavouriteRepository, options: tuple[str, str], message: str
):
    result = dps("set", "Night Owl", "--pronouns", "they/them", *options)

    assert result.exit_code == 1
    assert message in " ".join((result.output + str(result.exception or "")).split())
    assert repository.all() == []


def test_a_favourite_without_a_profile_says_so(
    repository: FavouriteRepository, favourite: Favourite
):
    repository.add(favourite)

    assert "Coding has no profile yet" in dps("show", "Coding").output
    assert json.loads(dps("show", "Coding", "--json").output) == {}


def test_open_names_the_place_when_no_app_takes_the_link(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(profile_cli, "open_profile_settings", lambda: False)
    result = dps("open")
    assert result.exit_code == 1
    assert "User Settings > Profiles" in " ".join(result.output.split())

    monkeypatch.setattr(profile_cli, "open_profile_settings", lambda: True)
    assert dps("open").exit_code == 0
