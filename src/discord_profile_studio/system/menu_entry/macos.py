import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

from discord_profile_studio import __version__
from discord_profile_studio.assets import ICON_MACOS
from discord_profile_studio.core.logging import get
from discord_profile_studio.system.launcher import APP_ID, BUNDLED, TITLE
from discord_profile_studio.system.menu_entry.base import MenuEntry

SIGN_SECONDS = 30.0
# The name in the question that the keychain asks about a token
PYTHON = "discord-profile-studio"

# What macOS reads about the application, also about the one of tools/bundle.spec
INFO = {
    "CFBundleIdentifier": APP_ID,
    "CFBundleName": TITLE,
    "CFBundleShortVersionString": __version__,
    "CFBundleVersion": __version__,
    "LSApplicationCategoryType": "public.app-category.utilities",
    "NSHighResolutionCapable": True,
    # Without a reason macOS refuses questions to the players, and does not ask the user
    "NSAppleEventsUsageDescription": "Shows on Discord what Music and Spotify play.",
}

log = get(__name__)


# The program itself: the python of a framework build only starts this one
def _python() -> Path:
    framework = Path(sys.base_prefix) / "Resources/Python.app/Contents/MacOS/Python"
    return (
        framework if framework.is_file() else Path(getattr(sys, "_base_executable", sys.executable))
    )


# A bundle with Python in it: macOS takes the name and the icon of a program from the bundle that
# its path is in, so with a plain call of Python both would be Python's
class MacMenu(MenuEntry):
    def __init__(self, folder: Path | None = None) -> None:
        self.bundle: Path = (folder or Path.home() / "Applications") / f"{TITLE}.app"
        self.info: Path = self.bundle / "Contents/Info.plist"

    @property
    def launcher(self) -> Path:
        return self.bundle / "Contents/MacOS" / TITLE

    def install(self) -> Path:
        if BUNDLED:
            msg = "it is an application already, so its place is the Applications folder"
            raise FileExistsError(msg)

        if self.bundle.exists() and not self._ours():
            msg = f"{self.bundle} is another program"
            raise FileExistsError(msg)

        self.remove()
        resources = self.bundle / "Contents/Resources"
        python = self.launcher.with_name(PYTHON)

        for folder in (resources, python.parent):
            folder.mkdir(parents=True, exist_ok=True)

        with Image.open(ICON_MACOS) as icon:
            icon.save(resources / "icon.icns")

        self.launcher.write_text(self._script(), encoding="utf-8")
        self.launcher.chmod(0o755)
        self.info.write_bytes(plistlib.dumps(self._plist()))

        if not self._sign(python):
            python.unlink(missing_ok=True)
            python.symlink_to(_python())

        return self.bundle

    # A copy of Python with the ID of the studio, for the notifications: macOS takes their sender
    # from the signature. False where the copy does not run, as with a Python that looks for its
    # library next to itself
    def _sign(self, python: Path) -> bool:
        sign = ("codesign", "--force", "--sign", "-")

        try:
            shutil.copyfile(_python(), python)
            python.chmod(0o755)

            for command in (
                (*sign, "--identifier", APP_ID, python),
                (python, "-c", ""),
                (*sign, self.bundle),
            ):
                subprocess.run(  # noqa: S603
                    command,
                    env={**os.environ, "PYTHONEXECUTABLE": sys.executable},
                    capture_output=True,
                    timeout=SIGN_SECONDS,
                    check=True,
                )
        except (OSError, subprocess.SubprocessError) as e:
            log.info("the application uses a link to Python: %s", e)
            return False

        return True

    def remove(self) -> bool:
        if not self._ours():
            return False

        shutil.rmtree(self.bundle)
        return True

    def _ours(self) -> bool:
        try:
            return plistlib.loads(self.info.read_bytes()).get("CFBundleIdentifier") == APP_ID
        except (FileNotFoundError, plistlib.InvalidFileException):
            return False

    # The variable names the Python of the environment, which the one in the bundle does not know.
    # It also takes over when an update removed the files that the one in the bundle needs
    def _script(self) -> str:
        return (
            "#!/bin/sh\n"
            f"export PYTHONEXECUTABLE={shlex.quote(sys.executable)}\n"
            f'python="$(dirname "$0")/{PYTHON}"\n'
            '"$python" -S -c "" >/dev/null 2>&1 || python=$PYTHONEXECUTABLE\n'
            'exec "$python" -P -m discord_profile_studio gui "$@"\n'
        )

    def _plist(self) -> dict[str, str | bool | list[str]]:
        return INFO | {
            "CFBundleExecutable": TITLE,
            "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL",
            # Without it a script counts as an Intel program and asks for Rosetta
            "LSArchitecturePriority": ["arm64", "x86_64"],
        }
