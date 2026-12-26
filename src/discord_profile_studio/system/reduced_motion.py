import subprocess
import sys

# The setting of GNOME, which KDE and other desktops keep in step
GSETTINGS = ("gsettings", "get", "org.gnome.desktop.interface", "enable-animations")
MACOS = ("defaults", "read", "com.apple.universalaccess", "reduceMotion")
TIMEOUT = 1.0


# True when the person asked the system for less movement
def reduced() -> bool:
    if sys.platform == "win32":
        return not _windows_animates()

    if sys.platform == "darwin":
        return _output(MACOS) == "1"

    return _output(GSETTINGS) == "false"


# Empty where the program or the setting is missing
def _output(command: tuple[str, ...]) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""

    return done.stdout.strip()


if sys.platform == "win32":
    import ctypes

    SPI_GETCLIENTAREAANIMATION = 0x1042

    def _windows_animates() -> bool:
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0
        )
        return bool(on.value)
