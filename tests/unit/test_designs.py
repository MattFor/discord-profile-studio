# The designs that the website offers for File > Import
import re
from pathlib import Path

import pytest

from discord_profile_studio.core.validation import validate_presence
from discord_profile_studio.storage.document import from_text

ROOT = Path(__file__).parents[2]
DESIGNS = sorted((ROOT / "site/designs").glob("*.json"))
ADDRESS = "https://dps.mattfor.com/designs/"


@pytest.mark.parametrize("path", DESIGNS, ids=lambda path: path.stem)
def test_a_design_opens_and_its_pictures_are_on_the_site(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    [favourite] = from_text(text)

    pictures = re.findall(rf"{ADDRESS}([^\"]+)", text)
    assert pictures
    assert [name for name in pictures if not (path.parent / name).is_file()] == []

    # Only the ID of an application is left to fill in, and none of a real one is in the file
    assert favourite.presence.client_id == ""
    assert {widget.application_id for widget in favourite.widgets} <= {""}
    favourite.presence.client_id = "123456789012345678"
    assert validate_presence(favourite.presence) == {}


def test_the_page_shows_every_design() -> None:
    listed = re.findall(r'^    \("([a-z-]+)", "', (ROOT / "tools/site.py").read_text("utf-8"), re.M)

    assert sorted(listed) == [path.stem for path in DESIGNS]
