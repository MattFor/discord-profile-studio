from discord_profile_studio.system.platform import is_windows
from discord_profile_studio.tray.backends._pystray import PystrayBackend

# The longest texts that Windows takes, one less than its buffers
TITLE_LENGTH = 63
MESSAGE_LENGTH = 255


class WindowsTray(PystrayBackend):
    name = "windows"

    def available(self) -> bool:
        return is_windows()

    def notify(self, title: str, message: str) -> bool:
        with self._lock:
            icon = self._icon

        if icon is None:
            return False

        icon.notify(message[:MESSAGE_LENGTH], title[:TITLE_LENGTH])
        return True
