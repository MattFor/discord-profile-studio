# The Windows program that brings its own Python: pyinstaller tools/windows.spec, on Windows
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
NAME = "Discord Profile Studio"
PACKAGE = "discord_profile_studio"
# The module and function of each program, and whether it has a console
PROGRAMS = {
    NAME: (f"{PACKAGE}.gui.app", "run", False),
    "dps": (f"{PACKAGE}.cli.app", "main", True),
    "dps-browser-host": (f"{PACKAGE}.browser.host", "main", True),
}
scripts = []

for name, (module, function, _) in PROGRAMS.items():
    script = Path(workpath) / f"{name}.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(f"from {module} import {function}\n\n{function}()\n", encoding="utf-8")
    scripts.append(str(script))

found = Analysis(
    scripts,
    pathex=[str(ROOT / "src")],
    datas=[*collect_data_files(PACKAGE), (str(ROOT / "LICENSE"), ".")],
    # The commands import each other by name
    hiddenimports=collect_submodules(PACKAGE),
    excludes=["pytest", "numpy"],
)
modules = PYZ(found.pure)
programs = [
    EXE(
        modules,
        # Its own script, and what PyInstaller runs before it
        [script for script in found.scripts if script[0] == name or script[0] not in PROGRAMS],
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(ROOT / "src" / PACKAGE / "assets/icons/icon.ico"),
    )
    for name, (_, _, console) in PROGRAMS.items()
]

COLLECT(*programs, found.binaries, found.datas, name=NAME)
