# The studio with its own Python: a folder on Windows and Linux, an application on macOS.
# pyinstaller tools/bundle/bundle.spec
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parents[1]
NAME = "Discord Profile Studio"
PACKAGE = "discord_profile_studio"
ICONS = ROOT / "src" / PACKAGE / "assets/icons"
# The module and function of each program, and whether it has a console
PROGRAMS = {
    NAME: (f"{PACKAGE}.gui.app", "run", False),
    "dps": (f"{PACKAGE}.cli.app", "main", True),
    "dps-browser-host": (f"{PACKAGE}.browser.host", "main", True),
}
# The libraries in the folder are for the studio only, not for the browser or the file manager that
# it starts
CLEAN = """import os

before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
os.environ.pop("LD_LIBRARY_PATH", None)

if before:
    os.environ["LD_LIBRARY_PATH"] = before

"""
scripts = []

for name, (module, function, _) in PROGRAMS.items():
    script = Path(workpath) / f"{name}.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    clean = CLEAN if sys.platform == "linux" else ""
    script.write_text(f"{clean}from {module} import {function}\n\n{function}()\n", encoding="utf-8")
    scripts.append(str(script))

found = Analysis(
    scripts,
    pathex=[str(ROOT / "src")],
    datas=[*collect_data_files(PACKAGE), *copy_metadata("mcp"), (str(ROOT / "LICENSE"), ".")],
    # The commands import each other by name, and Tk asks Pillow for this module
    hiddenimports=[*collect_submodules(PACKAGE), "PIL._tkinter_finder"],
    excludes=["pytest", "numpy"],
)

# These read the font settings of the system, so an older copy misreads those of a newer system.
# The others are what the ones of the system load
if sys.platform == "linux":
    system = {"brotlicommon", "brotlidec", "expat", "fontconfig", "freetype", "png16", "uuid", "z"}
    found.binaries = [
        entry
        for entry in found.binaries
        if Path(entry[0]).name.split(".")[0].removeprefix("lib") not in system
    ]

modules = PYZ(found.pure)
programs = [
    EXE(
        modules,
        # Its own script, and what PyInstaller runs before it
        [script for script in found.scripts if script[0] == name or script[0] not in PROGRAMS],
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(ICONS / "icon.ico") if sys.platform == "win32" else None,
    )
    for name, (_, _, console) in PROGRAMS.items()
]
folder = COLLECT(*programs, found.binaries, found.datas, name=NAME)

if sys.platform == "darwin":
    from discord_profile_studio.system.menu_entry.macos import INFO

    BUNDLE(
        folder,
        name=f"{NAME}.app",
        icon=str(ICONS / "icon_macos.png"),
        bundle_identifier=INFO["CFBundleIdentifier"],
        version=INFO["CFBundleVersion"],
        info_plist=INFO | {"CFBundleExecutable": NAME, "LSBackgroundOnly": False},
    )
