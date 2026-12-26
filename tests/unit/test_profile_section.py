import tkinter as tk
from pathlib import Path

import pytest

from discord_profile_studio.gui import files
from discord_profile_studio.gui.components.accent_dialog import AccentDialog
from discord_profile_studio.gui.editor.profile_fields import (
    GONE,
    NO_PICTURE,
    LabelledColour,
    LabelledText,
)
from discord_profile_studio.gui.editor.sections import profile as profile_module
from discord_profile_studio.gui.editor.sections.profile import (
    NO_APP,
    OPENED,
    PAGE_OF,
    PAGES,
    ProfileSection,
)
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import Profile
from discord_profile_studio.models.profile import CAPTIONS
from discord_profile_studio.storage import pictures

pytestmark = pytest.mark.gui

ABOUT = "Synths and trains.\nCommissions open."


@pytest.fixture
def section(root: tk.Tk, state: AppState) -> ProfileSection:
    state.current.profile = Profile("Owl", "they/them", ABOUT, primary_color="#2F6F5E")
    section = ProfileSection(root, state)
    section.build()
    section.pack(fill="both", expand=True)
    root.geometry("900x700")
    root.deiconify()
    root.update()
    return section


def about(section: ProfileSection) -> tk.Text:
    field = section.fields["about"]
    assert isinstance(field, LabelledText)
    return field.text


def summaries(section: ProfileSection) -> dict[str, str]:
    return {item.key: item.summary for item in section.rail.items}


def buttons(section: ProfileSection) -> dict[str, str]:
    return {
        name: str(button.cget("text"))
        for name, (cell, _, button) in section.values.items()
        if cell.winfo_manager()
    }


def test_every_part_of_a_profile_has_a_field_on_a_page(section: ProfileSection):
    assert section.fields.keys() | section.pictures.keys() == CAPTIONS.keys() == PAGE_OF.keys()
    assert set(PAGE_OF.values()) | {"copy"} == PAGES.keys()
    assert [item.key for item in section.rail.items] == list(PAGES)


def test_the_fields_show_the_profile_and_edits_reach_the_favourite(
    section: ProfileSection, state: AppState
):
    assert section.fields["display_name"].variable.get() == "Owl"
    assert about(section).get("1.0", "end-1c") == ABOUT
    assert not state.dirty

    about(section).insert("end", "\nThird line")
    section.update()
    section.fields["status"].variable.set("Mixing")

    assert state.current.profile.about == f"{ABOUT}\nThird line"
    assert state.current.profile.status == "Mixing"
    assert state.dirty
    # The rest of the favourite is left alone
    assert state.current.presence == state.loaded.presence


def test_reading_another_favourite_is_no_edit(section: ProfileSection, state: AppState):
    seen: list[object] = []
    state.subscribe(seen.append)
    state.current.profile = Profile("Fox", about="New")

    section.read()
    section.update()

    assert about(section).get("1.0", "end-1c") == "New"
    assert seen == []
    assert not state.dirty


def test_a_wrong_value_is_marked_in_its_field_and_on_its_page(section: ProfileSection):
    about(section).insert("end", "x" * 200)
    section.fields["accent_color"].variable.set("teal")
    section.update()

    assert section.fields["about"].problem.get().startswith("Use at most 190 characters")
    assert section.fields["about"].entry.instate(["invalid"])
    assert summaries(section)["text"] == "1 field to fix"
    assert summaries(section)["colours"] == "1 field to fix"


def test_tab_leaves_the_long_text(section: ProfileSection):
    text = about(section)
    text.focus_force()
    section.update()
    text.event_generate("<Tab>")
    section.update()

    assert section.focus_get() is section.fields["status"].entry
    assert text.get("1.0", "end-1c") == ABOUT


def test_a_chosen_picture_is_kept_and_removed(
    section: ProfileSection, state: AppState, picture: Path, monkeypatch: pytest.MonkeyPatch
):
    field = section.pictures["avatar"]
    assert field.thumb.cget("text") == NO_PICTURE
    assert field.remove_button.instate(["disabled"])

    monkeypatch.setattr(files, "open_files", lambda *_, **__: [picture])  # pyright: ignore[reportUnknownLambdaType]
    field.choose()

    assert state.current.profile.avatar == pictures.keep(picture)
    assert field.notice.get() == "256 x 256"
    assert summaries(section)["images"] == "Avatar"

    field.remove_button.invoke()
    assert state.current.profile.avatar == ""


def test_a_file_that_is_no_picture_changes_nothing(
    section: ProfileSection, state: AppState, tmp_path: Path
):
    text = tmp_path / "notes.txt"
    text.write_text("hello")
    section.pictures["banner"].take(text)

    assert "notes.txt is not a PNG" in section.pictures["banner"].notice.get()
    assert not state.dirty


def test_a_picture_that_is_gone_says_so_and_is_not_copied(section: ProfileSection, state: AppState):
    state.current.profile.avatar = "0" * 32 + ".png"
    section.read()

    assert section.pictures["avatar"].notice.get() == GONE
    assert "avatar" not in buttons(section)


def test_a_colour_comes_from_the_dialog(
    section: ProfileSection, state: AppState, monkeypatch: pytest.MonkeyPatch
):
    field = section.fields["primary_color"]
    assert isinstance(field, LabelledColour)
    assert field.swatch.cget("background") == "#2F6F5E"

    def pick(dialog: AccentDialog) -> None:
        assert dialog.title() == "Theme primary"
        assert dialog.picker.value.get() == "#2F6F5E"
        dialog.picker.value.set("#112233")
        dialog.destroy()

    monkeypatch.setattr(AccentDialog, "show", pick)
    field.choose()

    assert state.current.profile.primary_color == "#112233"
    assert field.swatch.cget("background") == "#112233"


def test_the_copy_page_lists_the_filled_values_and_marks_the_copied_ones(
    section: ProfileSection, state: AppState, picture: Path
):
    section.pictures["avatar"].take(picture)
    section.open_page("copy")
    section.update()
    assert list(buttons(section)) == [
        "display_name",
        "pronouns",
        "avatar",
        "primary_color",
        "about",
    ]

    section.values["about"][2].invoke()
    assert section.clipboard_get() == ABOUT
    section.values["avatar"][2].invoke()
    assert Path(section.clipboard_get()).read_bytes() == picture.read_bytes()
    assert [name for name, text in buttons(section).items() if text == "Copied"] == [
        "avatar",
        "about",
    ]

    # A new value has to be copied again
    section.fields["about"].variable.set("Changed")
    assert buttons(section)["about"] == "Copy"

    state.current.profile = Profile()
    section.read()
    assert buttons(section) == {}
    assert section.nothing.winfo_manager()
    assert summaries(section)["copy"] == "Nothing yet"


@pytest.mark.parametrize(("opens", "said"), [(True, OPENED), (False, NO_APP)])
def test_use_opens_the_settings_and_the_values(
    section: ProfileSection, monkeypatch: pytest.MonkeyPatch, *, opens: bool, said: str
):
    used: list[str] = []
    section.on_use = lambda: used.append("used")
    monkeypatch.setattr(profile_module, "open_profile_settings", lambda: opens)

    section.use()

    assert used == ["used"]
    assert section.rail.selected == "copy"
    assert section.status.get() == said
