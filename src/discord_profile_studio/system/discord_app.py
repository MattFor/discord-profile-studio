import shutil
import subprocess
import sys
import webbrowser

# The page of Discord's settings with the display name, the pronouns, the pictures and the colours
PROFILE_LINK = "discord://-/settings/profile-customization"
PROFILE_PLACE = "User Settings > Profiles"


# False when no Discord app on this system takes its links
def open_profile_settings() -> bool:
    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "discord"))
        except OSError:
            return False
    elif sys.platform != "darwin" and not _linux_handler():
        return False

    return webbrowser.open(PROFILE_LINK)


# A browser would take the link otherwise, and show an error page
def _linux_handler() -> str:
    tool = shutil.which("xdg-mime")

    if tool is None:
        return ""

    asked = [tool, "query", "default", "x-scheme-handler/discord"]

    try:
        done = subprocess.run(asked, capture_output=True, text=True, timeout=5, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return ""

    return done.stdout.strip()
