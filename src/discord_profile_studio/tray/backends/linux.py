from collections.abc import Callable
from functools import partial
from typing import Any

import pystray

from discord_profile_studio.system.platform import has_display, is_linux
from discord_profile_studio.tray.backends._pystray import PystrayBackend


class LinuxTray(PystrayBackend):
    name = "linux"

    def available(self) -> bool:
        return is_linux() and has_display()

    # pystray falls back to X11, without a menu, where GTK or AppIndicator is missing
    def icon_type(self) -> Callable[..., Any]:
        if pystray.Icon.__module__ != "pystray._xorg":
            return super().icon_type()

        from discord_profile_studio.tray.backends._x11 import X11Icon  # noqa: PLC0415

        return partial(X11Icon, popup=self.open_popup)
