import plistlib
import shlex
import shutil
import sys
from pathlib import Path

from PIL import Image

from discord_profile_studio import __version__
from discord_profile_studio.assets import ICON_MACOS
from discord_profile_studio.system.launcher import APP_ID, TITLE
from discord_profile_studio.system.menu_entry.base import MenuEntry


# The program itself: the python of a framework build only starts this one
def _python() -> Path:
    framework = Path(sys.base_prefix) / "Resources/Python.app/Contents/MacOS/Python"
    return (
        framework if framework.is_file() else Path(getattr(sys, "_base_executable", sys.executable))
    )


# A bundle with a link to Python: macOS takes the name and the icon of a program from the bundle
# that its path is in, so with a plain call of Python both would be Python's
class MacMenu(MenuEntry):
    def __init__(self, folder: Path | None = None) -> None:
        self.bundle: Path = (folder or Path.home() / "Applications") / f"{TITLE}.app"
        self.info: Path = self.bundle / "Contents/Info.plist"

    @property
    def launcher(self) -> Path:
        return self.bundle / "Contents/MacOS" / TITLE

    def install(self) -> Path:
        if self.bundle.exists() and not self._ours():
            msg = f"{self.bundle} is another program"
            raise FileExistsError(msg)

        resources = self.bundle / "Contents/Resources"
        python = self.launcher.with_name("python")

        for folder in (resources, python.parent):
            folder.mkdir(parents=True, exist_ok=True)

        with Image.open(ICON_MACOS) as icon:
            icon.save(resources / "icon.icns")

        python.unlink(missing_ok=True)
        python.symlink_to(_python())
        self.launcher.write_text(self._script(), encoding="utf-8")
        self.launcher.chmod(0o755)
        self.info.write_bytes(plistlib.dumps(self._plist()))
        # The Finder looks at the icon again when the folder is newer
        self.bundle.touch()
        return self.bundle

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

    # The variable names the Python of the environment, which the link does not know
    def _script(self) -> str:
        return (
            "#!/bin/sh\n"
            f"export PYTHONEXECUTABLE={shlex.quote(sys.executable)}\n"
            'exec "$(dirname "$0")/python" -P -m discord_profile_studio gui "$@"\n'
        )

    def _plist(self) -> dict[str, object]:
        return {
            "CFBundleIdentifier": APP_ID,
            "CFBundleName": TITLE,
            "CFBundleExecutable": TITLE,
            "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSApplicationCategoryType": "public.app-category.utilities",
            # Without it a script counts as an Intel program and asks for Rosetta
            "LSArchitecturePriority": ["arm64", "x86_64"],
            "NSHighResolutionCapable": True,
        }
