# pystray draws its X11 window without transparency, which leaves black corners and stray colours
# around the icon, and it never asks for the clicks on it
import logging
import time
from collections.abc import Callable
from functools import partial
from typing import Any

from PIL import Image
from pystray._xorg import Icon
from Xlib import X, Xatom, Xutil
from Xlib.error import BadDrawable

RIGHT = 3
MIN_SIZE = 24
ALPHA_DEPTH = 32


# No fault: GNOME has no tray, and a panel can start after the studio. pystray adds a traceback
def surprising(record: logging.LogRecord) -> bool:
    return record.getMessage() != "Failed to dock icon"


logging.getLogger("pystray._base").addFilter(surprising)


# X11 wants the colours already multiplied by the alpha. A tray without transparency ignores the
# fourth byte, so the icon is on black there
def pixels(image: Image.Image, size: tuple[int, int]) -> bytes:
    scaled = image.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    return scaled.convert("RGBa").tobytes("raw", "BGRa")


# Xlib returns at once when another thread is still sending, and can leave the request behind. An
# icon whose window was not closed that way never ends. Its sync can wait forever in that case
def flush(connection: Any) -> None:
    connection.flush()

    while connection.request_queue:
        time.sleep(0.001)
        connection.flush()


class X11Icon(Icon):
    _alpha: bool = False

    def __init__(self, *args: Any, popup: Callable[[int, int], None], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._popup: Callable[[int, int], None] = popup
        self._display.flush = partial(flush, self._display.display)

        # Not at the press: X keeps the pointer for this window until the button is up
        self._message_handlers[X.ButtonRelease] = self._on_button_release

        # A panel that starts, or starts again, after the icon tells the root window
        self._requests: Callable[[Any], None] = self._message_handlers[X.ClientMessage]
        self._message_handlers[X.ClientMessage] = self._on_client_message
        self._display.screen().root.change_attributes(event_mask=X.StructureNotifyMask)
        self._manager: int = self._display.intern_atom("MANAGER")

    def _on_client_message(self, event: Any) -> None:
        if event.client_type != self._manager:
            self._requests(event)
        elif event.data[1][1] == self._net_system_tray_sx and self.visible:
            self._assert_docked()

    # Only the tray knows the visual, and at login it can start after the studio. The first window
    # stays, because another thread may be sending it a message
    def _assert_docked(self) -> None:
        visual = None if self._alpha else self._tray_visual()

        if visual is not None:
            self._window: Any = self._alpha_window(visual)
            self._gc: Any = self._window.create_gc()
            self._alpha = True

        super()._assert_docked()

    # Xlib writes a name in Latin-1, and any other letter in it ends the icon
    def _create_window(self) -> Any:
        title, self._title = self._title, ""
        window = super()._create_window()
        self._title: str = title
        self._name_window(window)
        window.change_attributes(event_mask=self._events_wanted())
        return window

    def _name_window(self, window: Any) -> None:
        kind = self._display.intern_atom("UTF8_STRING")

        for name in (Xatom.WM_NAME, self._display.intern_atom("_NET_WM_NAME")):
            window.change_property(name, kind, 8, self._title.encode())

    def _update_title(self) -> None:
        self._name_window(self._window)

    def _alpha_window(self, visual: int) -> Any:
        root = self._display.screen().root
        window = root.create_window(
            *(-1, -1, 1, 1, 0, ALPHA_DEPTH, X.InputOutput, visual),
            background_pixel=0,
            border_pixel=0,
            colormap=root.create_colormap(visual, X.AllocNone),
            event_mask=self._events_wanted(),
        )
        window.set_wm_class(f"{self.name}SystemTrayIcon", self.name)
        self._name_window(window)
        # Without it the panel of XFCE takes the icon for an empty one and puts it off the screen
        window.set_wm_normal_hints(flags=Xutil.PMinSize, min_width=MIN_SIZE, min_height=MIN_SIZE)
        window.change_property(
            self._xembed_info,
            self._xembed_info,
            32,
            [self._XEMBED_VERSION, self._XEMBED_MAPPED],
        )
        return window

    def _events_wanted(self) -> int:
        return X.ExposureMask | X.StructureNotifyMask | X.ButtonPressMask | X.ButtonReleaseMask

    def _tray_visual(self) -> int | None:
        tray = self._get_systray_manager()

        if not tray:
            return None

        found = tray.get_full_property(
            self._display.intern_atom("_NET_SYSTEM_TRAY_VISUAL"), X.AnyPropertyType
        )
        visual = found.value[0] if found and found.value else None
        depths = self._display.screen().allowed_depths
        known = {
            v.visual_id for depth in depths if depth.depth == ALPHA_DEPTH for v in depth.visuals
        }
        return visual if visual in known else None

    def _draw(self) -> None:
        try:
            area = self._window.get_geometry()
            size = (area.width, area.height)
            image: Any = self.icon
            data = pixels(image, size)
            self._window.put_image(self._gc, 0, 0, *size, X.ZPixmap, area.depth, 0, data)
        except BadDrawable:
            # The window is gone
            return

    def _on_button_release(self, event: Any) -> None:
        if event.detail == RIGHT:
            self._popup(event.root_x, event.root_y)
