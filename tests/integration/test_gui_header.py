import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.core import activity
from discord_profile_studio.core.config import Settings
from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.gui import app as app_module, theme
from discord_profile_studio.gui.app import LISTED, NO_FAVOURITES, Application
from discord_profile_studio.gui.components.header import Header
from discord_profile_studio.gui.components.status_bar import QUIET
from discord_profile_studio.gui.guide import Guide
from discord_profile_studio.gui.markdown import slug
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.storage.document import to_text
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.conftest import FakeAutostart
from tests.integration.test_gui_smoke import (
    FIXTURES,
    application,
    make,
    no_image_loads,
    notified,
    pump,
    repository,
    runner,
    saved_settings,
)

__all__ = [
    "application",
    "make",
    "no_image_loads",
    "notified",
    "repository",
    "runner",
    "saved_settings",
]
pytestmark = pytest.mark.gui


def labels(menu: tk.Menu) -> list[str]:
    last = menu.index("end")
    kinds = [] if last is None else [(i, menu.type(i)) for i in range(last + 1)]
    return [str(menu.entrycget(i, "label")) for i, kind in kinds if kind != "separator"]


# What Tk runs before it shows a menu
def opening(menu: tk.Menu) -> None:
    menu.tk.call(str(menu.cget("postcommand")))


def file_menu(application: Application) -> tk.Menu:
    return application.header.menus["File"]


def names_menu(application: Application) -> tk.Menu:
    menu: tk.Menu = application.nametowidget(application.header.switcher.cget("menu"))
    opening(menu)
    return menu


def file_state(application: Application, label: str) -> str:
    file = file_menu(application)
    opening(file)
    return str(file.entrycget(label, "state"))


@pytest.fixture
def three(application: Application, repository: FavouriteRepository) -> Application:
    for name in ("One", "Two", "Three"):
        repository.add(Favourite(name=name))

    application.list_favourites()
    application.load("Two")
    return application


def test_the_header_names_the_open_favourite_and_its_unsaved_changes(three: Application):
    header = three.header
    assert header.switcher.cget("text") == "Two"
    assert header.unsaved.cget("text") == ""

    three.state_store.dirty = True
    assert header.unsaved.cget("text") == "Unsaved changes"


def test_the_switcher_lists_the_favourites_and_opens_one(three: Application):
    menu = names_menu(three)
    assert labels(menu) == ["One", "Three", "Two"]
    assert three.opened.get() == "Two"

    menu.invoke("Three")

    assert three.state_store.current.name == "Three"
    assert three.header.switcher.cget("text") == "Three"


def test_choosing_the_open_favourite_keeps_its_changes(three: Application):
    three.state_store.dirty = True

    names_menu(three).invoke("Two")

    assert three.state_store.dirty


def test_a_long_list_ends_with_a_way_to_the_whole_one(
    application: Application, repository: FavouriteRepository
):
    assert labels(names_menu(application)) == [NO_FAVOURITES]

    for number in range(LISTED + 2):
        repository.add(Favourite(name=f"Fav {number}"))

    application.list_favourites()
    menu = names_menu(application)
    assert f"All {LISTED + 2} favourites" in labels(menu)
    assert len([label for label in labels(menu) if label.startswith("Fav")]) == LISTED

    menu.invoke(f"All {LISTED + 2} favourites")
    assert not application.folded.get()


def test_file_actions_need_a_saved_favourite(three: Application):
    actions = ["Rename...", "Duplicate", "Delete...", "Export..."]
    assert [file_state(three, label) for label in actions] == ["normal"] * 4
    assert file_state(three, "Revert to saved...") == "disabled"

    three.state_store.dirty = True
    assert file_state(three, "Revert to saved...") == "normal"

    three.state_store.dirty = False
    three.new()
    states = [file_state(three, label) for label in [*actions, "Revert to saved..."]]
    assert states == ["disabled"] * 5


def test_revert_asks_and_brings_the_stored_favourite_back(
    three: Application, mocker: MockerFixture
):
    ask = mocker.patch.object(messagebox, "askyesno", return_value=False)
    three.state_store.current.presence.details = "Changed"
    three.state_store.dirty = True

    three.revert()
    assert three.state_store.current.presence.details == "Changed"

    ask.return_value = True
    three.revert()
    assert three.state_store.current.presence.details == ""
    assert not three.state_store.dirty
    assert three.status.message.get() == "Went back to the saved Two"


def test_rename_from_the_menu(
    three: Application, repository: FavouriteRepository, mocker: MockerFixture
):
    ask = mocker.patch.object(app_module, "ask_text", return_value="Second")

    three.header.menus["File"].invoke("Rename...")

    assert ask.call_args.args[3] == "Two"
    assert {favourite.name for favourite in repository.all()} == {"One", "Second", "Three"}
    assert three.header.switcher.cget("text") == "Second"


def test_import_takes_exports_and_customrp_presets_together(
    application: Application,
    repository: FavouriteRepository,
    mocker: MockerFixture,
    tmp_path: Path,
):
    export = tmp_path / "mine.json"
    export.write_text(to_text([Favourite(name="Mine")]), encoding="utf-8")
    chosen = (str(export), str(FIXTURES / "preset.crp"))
    mocker.patch.object(filedialog, "askopenfilenames", return_value=chosen)

    application.import_files()

    assert application.status.message.get() == "Imported 2 favourites"
    assert "Mine" in {favourite.name for favourite in repository.all()}


def test_the_settings_menu_reads_and_stores_its_switches(
    application: Application, saved_settings: list[Settings], login_entry: FakeAutostart
):
    login_entry.active = True
    opening(application.nametowidget(file_menu(application).entrycget("Settings", "menu")))
    assert application.autostart.get()
    assert application.close_to_tray.get()

    application.set_close_to_tray(on=False)
    assert saved_settings[-1].close_to_tray is False

    application.set_autostart(on=False)
    assert saved_settings[-1].autostart is False
    assert not login_entry.active


def test_a_failing_login_entry_is_reported(application: Application, login_entry: FakeAutostart):
    login_entry.error = AutostartError("no login entries here")

    application.set_autostart(on=True)

    assert application.status.error
    assert application.status.message.get() == "No login entries here"


def test_the_console_shows_a_call_of_another_thread(application: Application):
    status = application.status
    assert status.console.get() == QUIET

    def call() -> None:
        with activity.record("GET", "https://discord.com/api/v10/users/@me") as made:
            made.result = "200"

    thread = threading.Thread(target=call)
    thread.start()
    thread.join()
    pump(application, lambda: status.console.get() != QUIET)

    assert "GET 200 in" in status.console.get()
    assert status.console.get().endswith("discord.com/api/v10/users/@me")
    assert list(status.recent) == [status.console.get()]


def test_a_message_goes_over_the_console_and_moves_nothing(application: Application):
    status = application.status
    status.set_message("")
    application.update_idletasks()
    height = status.winfo_reqheight()
    assert status.message_label.winfo_manager() == ""

    status.set_message("Saved")
    application.update_idletasks()
    assert status.message_label.winfo_manager() == "pack"
    assert status.console_label.winfo_manager() == "pack"
    assert status.winfo_reqheight() == height


def test_a_closed_window_stops_listening(make: Callable[..., Application]):
    before = len(activity.listeners)
    window = make()
    assert len(activity.listeners) == before + 1

    window.destroy()
    assert len(activity.listeners) == before


@pytest.fixture
def guide(application: Application) -> Guide:
    application.deiconify()
    application.show_guide()
    application.update()
    assert application.guide is not None
    return application.guide


def test_the_guide_opens_once_and_escape_closes_it(application: Application, guide: Guide):
    application.show_guide()
    assert application.guide is guide

    guide.destroy()
    application.show_guide()
    assert application.guide is not guide


def test_the_guide_lists_its_topics_and_goes_to_one(guide: Guide):
    topic = slug("The tray")
    assert topic in guide.buttons
    assert guide.text.cget("state") == "disabled"

    guide.buttons[topic].invoke()
    guide.update()

    assert guide.text.yview()[0] > 0
    assert guide.buttons[topic].instate(["selected"])
    assert "The tray" in guide.text.get("@0,30 linestart", "@0,60 lineend")


def test_links_in_the_guide_stay_in_it_or_go_to_the_browser(
    guide: Guide, monkeypatch: pytest.MonkeyPatch
):
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", lambda url: bool(opened.append(url)) or True)

    guide.follow("#find-credentials")
    guide.update()
    assert guide.text.yview()[0] > 0
    assert opened == []

    guide.follow("https://example.com/")
    assert opened == ["https://example.com/"]


def test_the_guide_follows_the_theme(application: Application, guide: Guide):
    for name in ("light", "dark"):
        application.set_theme(name)
        application.update()
        assert str(guide.text.cget("background")) == theme.palette(name)["panel"]


def test_the_menu_buttons_follow_the_theme(application: Application):
    for name in ("light", "dark"):
        application.set_theme(name)
        application.update()

        for button in application.header.buttons:
            found: Any = button.cget("background")
            assert str(found) == theme.palette(name)["header"]


# Tk's plain menu button takes no colours there
def test_with_a_menu_bar_the_switcher_is_drawn_by_the_theme(application: Application):
    header = Header(application, tk.Menu(application))
    header.build(lambda menu: menu.add_command(label="One"))
    header.finish()
    header.show("One", dirty=False)

    assert header.buttons == []
    assert header.switcher.cget("text") == "One"
    names: tk.Menu = application.nametowidget(str(header.switcher.cget("menu")))
    opening(names)
    assert labels(names) == ["One"]
    style = str(header.switcher.cget("style"))
    colour: Any = ttk.Style(application).lookup(style, "background")
    assert colour == theme.palette(theme.current(application))["header"]


def test_a_submenu_opens_under_the_pointer(application: Application):
    if not application.header.x11:
        pytest.skip("only X11 leaves menus to Tk")

    application.deiconify()
    application.update()
    view = application.header.menus["View"]
    theme_menu: tk.Menu = application.nametowidget(str(view.entrycget("Theme", "menu")))
    application.tk.call("tk::MbPost", view.master)
    application.update()

    view.event_generate("<Enter>", x=30, y=4)
    view.event_generate("<Motion>", x=30, y=view.yposition("Theme") + 8)

    pump(application, lambda: bool(theme_menu.winfo_ismapped()))
    application.tk.call("tk::MenuUnpost", "")


def test_f10_opens_the_first_menu(application: Application):
    if application.aqua:
        pytest.skip("macOS has its own menu bar")

    first = application.tk.call("tk::MenuFind", application, "")
    assert application.nametowidget(str(first)).cget("text") == "File"
