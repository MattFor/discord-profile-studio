from discord_profile_studio.tray.actions import build_menu


def noop() -> None:
    pass


def test_the_menu_offers_show_presence_toggle_and_quit_with_show_as_default():
    menu = build_menu(lambda _: None, show=noop, toggle_presence=noop, quit_app=noop)

    labels = [item.label for item in menu.items if not item.separator]
    defaults = [item.label for item in menu.items if item.default]

    assert labels == ["Show", "Start/stop presence", "Quit"]
    assert defaults == ["Show"]


def test_a_click_only_enqueues_its_action():
    queued: list[object] = []
    ran: list[str] = []

    def show() -> None:
        ran.append("show")

    def toggle() -> None:
        ran.append("toggle")

    def quit_app() -> None:
        ran.append("quit")

    menu = build_menu(queued.append, show=show, toggle_presence=toggle, quit_app=quit_app)

    for item in menu.items:
        if item.action is not None:
            item.action()

    assert ran == []
    assert queued == [show, toggle, quit_app]
