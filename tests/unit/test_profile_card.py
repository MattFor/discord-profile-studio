import tkinter as tk
from pathlib import Path

import pytest

from discord_profile_studio.gui import theme
from discord_profile_studio.gui.preview.panel import MARGIN, PreviewPanel
from discord_profile_studio.gui.preview.profile_card import ABOUT_LINES, PLACEHOLDER
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import Profile
from discord_profile_studio.storage import pictures
from tests.unit.test_preview import option, settle, texts

pytestmark = pytest.mark.gui


@pytest.fixture
def panel(root: tk.Tk, state: AppState) -> PreviewPanel:
    panel = PreviewPanel(root, state)
    panel.build()
    panel.pack(fill="both", expand=True)
    root.geometry("420x500")
    root.deiconify()
    root.update()
    return panel


def drawn(panel: PreviewPanel) -> list[str]:
    return texts(panel.canvas, "profile-card")


def height(panel: PreviewPanel) -> int:
    box = panel.canvas.bbox("profile-card")
    assert box is not None
    return box[3] - box[1]


def test_an_empty_profile_shows_only_while_its_tab_is_open(panel: PreviewPanel):
    assert drawn(panel) == []
    first = panel.presence_top

    panel.show(Section.PROFILE)
    assert drawn(panel) == [PLACEHOLDER]
    assert panel.presence_top > first

    panel.show(Section.RPC)
    assert drawn(panel) == []
    assert panel.presence_top == first


def test_the_card_shows_the_texts_with_their_line_breaks(panel: PreviewPanel, state: AppState):
    state.current.profile = Profile("Owl", "they/them", "One\n\nThree", "Mixing the record")
    state.notify()

    assert drawn(panel) == ["Mixing the record", "Owl", "they/them", "One", "", "Three"]

    state.current.profile.about = "\n".join("abcdefghijkl")
    state.notify()
    assert drawn(panel)[-1] == "abcdefghijkl"[ABOUT_LINES - 1]


def test_the_other_tabs_scroll_past_the_card(root: tk.Tk, panel: PreviewPanel, state: AppState):
    state.current.profile = Profile("Owl", about="One\nTwo\nThree")
    state.notify()
    root.geometry("420x150")
    panel.show(Section.PROFILE)
    root.update()
    assert panel.canvas.canvasy(0) == 0

    panel.show(Section.RPC)
    root.update()
    assert panel.canvas.canvasy(0) == pytest.approx(panel.presence_top - MARGIN, abs=2)


def test_the_pictures_come_from_the_kept_copies(
    root: tk.Tk, panel: PreviewPanel, state: AppState, picture: Path
):
    name = pictures.keep(picture)
    state.current.profile = Profile("Owl", avatar=name, banner=name)
    state.notify()
    settle(root, panel.images)

    path = pictures.find(name)
    assert {source for source, _, _ in panel.images.images if isinstance(source, Path)} == {path}
    assert path not in {source for source, _, _ in panel.images.failed}


def test_the_theme_colours_follow_the_window(root: tk.Tk, panel: PreviewPanel, state: AppState):
    theme.apply(root, "dark")
    state.current.profile = Profile("Owl", primary_color="#2F6F5E", accent_color="#F2C14E")
    state.notify()
    root.update()

    def ring() -> str:
        items = panel.canvas.find_withtag("profile-card")
        disc = next(item for item in items if panel.canvas.type(item) == "oval")
        return option(panel.canvas, disc, "fill")

    dark = ring()
    theme.apply(root, "light")
    root.update()

    assert int(ring()[1:3], 16) > int(dark[1:3], 16)


# One colour alone is no theme on Discord
def test_half_a_theme_changes_nothing_but_the_banner(panel: PreviewPanel, state: AppState):
    state.current.profile = Profile("Owl", primary_color="#2F6F5E")
    state.notify()
    assert panel.profile.themed is None
    assert panel.profile.drawn == "#2f6f5e"

    state.current.profile.banner_color = "#112233"
    state.notify()
    assert panel.profile.drawn == "#112233"

    # A colour that is half typed
    state.current.profile.banner_color = "#1122"
    state.notify()
    assert panel.profile.drawn == "#2f6f5e"


def test_a_longer_status_makes_the_bubble_higher(panel: PreviewPanel, state: AppState):
    state.current.profile = Profile("Owl", status="Short")
    state.notify()
    short = height(panel)

    state.current.profile.status = "A status that needs a second line in the bubble"
    state.notify()
    assert height(panel) >= short
    assert "\n" in drawn(panel)[0]
