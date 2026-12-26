import shutil
import subprocess
import sys
from typing import Final

from discord_profile_studio.core.logging import get

APP_NAME: Final[str] = "Discord Profile Studio"
TIMEOUT: Final[float] = 5.0

# Reads title and message from argv, so neither is ever parsed as AppleScript
_APPLESCRIPT: Final[tuple[str, ...]] = (
    "on run argv",
    "display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
)

log = get(__name__)


def _command(title: str, message: str) -> list[str] | None:
    if sys.platform == "darwin":
        osascript = shutil.which("osascript")

        if osascript is None:
            return None

        script = [part for line in _APPLESCRIPT for part in ("-e", line)]
        return [osascript, *script, title, message]

    # Windows has no toast without a WinRT binding or a PowerShell detour that shows up as
    # PowerShell's own notification; the tray icon shows them there
    if sys.platform == "win32":
        return None

    notify_send = shutil.which("notify-send")

    if notify_send is not None:
        return [notify_send, f"--app-name={APP_NAME}", "--", title, message]

    gdbus = shutil.which("gdbus")

    if gdbus is not None:
        return [
            gdbus,
            "call",
            "--session",
            "--dest=org.freedesktop.Notifications",
            "--object-path=/org/freedesktop/Notifications",
            "--method=org.freedesktop.Notifications.Notify",
            APP_NAME,
            "0",
            "",
            title,
            message,
            "[]",
            "{}",
            "-1",
        ]

    return None


# Under the studio's name, where osascript shows its own
def _own_notification(title: str, message: str) -> bool:
    try:
        from discord_profile_studio.system import user_notifications  # noqa: PLC0415
    except ImportError:
        return False

    return user_notifications.notify(title, message)


def supported() -> bool:
    return _command("", "") is not None


# Never raises: a missing notification is no reason to stop what the caller was doing
def notify(title: str, message: str) -> bool:
    if sys.platform == "darwin" and _own_notification(title, message):
        return True

    command = _command(title, message)

    if command is None:
        return False

    try:
        result = subprocess.run(  # noqa: S603
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("could not show a notification: %s", e)
        return False

    if result.returncode != 0:
        log.warning("could not show a notification: %s", result.stderr.decode(errors="replace"))
        return False

    return True
