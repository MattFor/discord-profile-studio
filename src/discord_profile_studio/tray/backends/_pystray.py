import threading
from abc import ABC
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pystray
from PIL import Image, ImageDraw

from discord_profile_studio.core.paths import APP_NAME
from discord_profile_studio.tray.backends.base import TrayBackend
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

PLACEHOLDER_SIZE = 64
PLACEHOLDER_COLOR = (88, 101, 242, 255)  # blurple


def _callback(action: Callable[[], None] | None) -> Callable[[object, object], None] | None:
    if action is None:
        return None

    def invoke(_icon: object, _item: object) -> None:
        action()

    return invoke


def _checked(*, state: bool | None) -> Callable[[object], bool] | None:
    if state is None:
        return None

    def query(_item: object) -> bool:
        return state

    return query


def _entry(item: TrayMenuItem) -> pystray.MenuItem:
    if item.separator:
        return pystray.Menu.SEPARATOR

    if item.submenu is not None:
        return pystray.MenuItem(
            item.label,
            _convert(item.submenu),
            enabled=item.enabled,
            visible=item.visible,
        )

    return pystray.MenuItem(
        item.label,
        _callback(item.action),
        checked=_checked(state=item.checked),
        enabled=item.enabled,
        default=item.default,
        visible=item.visible,
    )


def _convert(items: list[TrayMenuItem]) -> pystray.Menu:
    return pystray.Menu(*(_entry(item) for item in items))


def _image(path: Path) -> Image.Image:
    if not path.is_file():
        return _placeholder()
    with Image.open(path) as source:
        return source.convert("RGBA")


def _placeholder() -> Image.Image:
    image = Image.new("RGBA", (PLACEHOLDER_SIZE, PLACEHOLDER_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (8, 8, PLACEHOLDER_SIZE - 8, PLACEHOLDER_SIZE - 8),
        fill=PLACEHOLDER_COLOR,
    )
    return image


class PystrayBackend(TrayBackend, ABC):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._icon: Any = None
        self._stopped = False

    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        with self._lock:
            if self._stopped:
                self._stopped = False
                return

            icon = pystray.Icon(
                APP_NAME,
                icon=_image(icon_path),
                title=tooltip,
                menu=_convert(menu.items),
            )
            self._icon = icon

        def on_ready(active: Any) -> None:
            active.visible = True

            with self._lock:
                if self._stopped:
                    active.stop()

        try:
            icon.run(setup=on_ready)
        finally:
            with self._lock:
                self._icon = None
                self._stopped = False

    def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        with self._lock:
            icon = self._icon

        if icon is None:
            return

        icon.icon = _image(icon_path)
        icon.title = tooltip
        icon.menu = _convert(menu.items)
        icon.update_menu()

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            icon = self._icon
            self._icon = None

        if icon is not None:
            icon.stop()
