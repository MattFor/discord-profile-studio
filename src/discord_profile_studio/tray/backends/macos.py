import threading
from pathlib import Path
from typing import Any, override

import AppKit  # pyright: ignore[reportMissingImports]
from Foundation import NSObject, NSThread  # pyright: ignore[reportMissingImports]
from PyObjCTools import AppHelper  # pyright: ignore[reportMissingImports]

from discord_profile_studio.system.platform import is_macos
from discord_profile_studio.tray.backends.base import TrayBackend
from discord_profile_studio.tray.menu import TrayMenu, TrayMenuItem

# Points, the height that Apple gives for a picture in the menu bar
ICON_SIZE = 18


class _Target(NSObject):
    def pick_(self, item: Any) -> None:
        item.representedObject()()


def _entry(item: TrayMenuItem, target: Any) -> Any:
    if item.separator:
        return AppKit.NSMenuItem.separatorItem()

    entry = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(item.label, None, "")
    entry.setEnabled_(item.enabled)
    entry.setState_(int(bool(item.checked)))

    if item.submenu is not None:
        entry.setSubmenu_(_menu(item.submenu, target))
    elif item.action is not None:
        entry.setTarget_(target)
        entry.setAction_("pick:")
        entry.setRepresentedObject_(item.action)

    return entry


def _menu(items: list[TrayMenuItem], target: Any) -> Any:
    menu = AppKit.NSMenu.alloc().init()
    # Or AppKit decides by itself which entries can be picked
    menu.setAutoenablesItems_(False)

    for item in items:
        if item.visible:
            menu.addItem_(_entry(item, target))

    return menu


# AppKit works on the main thread only, where Tk already runs its loop, so pystray, which wants a
# loop of its own there, cannot be used
class MacTray(TrayBackend):
    name = "macos"

    def __init__(self) -> None:
        self._stopped: threading.Event = threading.Event()
        self._active: bool = False
        self._item: Any = None
        self._target: Any = _Target.alloc().init()

    @override
    def available(self) -> bool:
        return is_macos()

    @override
    def run(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        if not self._stopped.is_set():
            self._active = True
            self.update(menu, icon_path, tooltip)

        self._stopped.wait()
        self._stopped.clear()

    @override
    def update(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        AppHelper.callAfter(self._show, menu, icon_path, tooltip)

    @override
    def stop(self) -> None:
        self._active = False
        self._stopped.set()

        # At a quit the loop ends next, and would not come to it
        if NSThread.isMainThread():
            self._hide()
        else:
            AppHelper.callAfter(self._hide)

    def _show(self, menu: TrayMenu, icon_path: Path, tooltip: str) -> None:
        if not self._active:
            return

        if self._item is None:
            self._item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
                AppKit.NSSquareStatusItemLength
            )

        image = AppKit.NSImage.alloc().initWithContentsOfFile_(str(icon_path))
        image.setSize_((ICON_SIZE, ICON_SIZE))
        image.setTemplate_(True)
        self._item.button().setImage_(image)
        self._item.button().setToolTip_(tooltip)
        self._item.setMenu_(_menu(menu.items, self._target))

    def _hide(self) -> None:
        if self._item is not None:
            AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(self._item)
            self._item = None
