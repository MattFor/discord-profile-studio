import sys

import typer

from discord_profile_studio.cli import autostart as login
from discord_profile_studio.cli.console import console, fail, line, success
from discord_profile_studio.system.launcher import TITLE
from discord_profile_studio.system.menu_entry import backend

app = typer.Typer(
    no_args_is_help=True,
    help="Put the studio in the application menu of the system.",
)


# On macOS the login entry starts the application of the menu, when there is one
def _update_login() -> None:
    if sys.platform == "darwin":
        entry = login.backend()

        if entry.enabled():
            entry.enable()


@app.command(help="Add the studio to the application menu, or update its entry.")
def install() -> None:
    try:
        path = backend().install()
        _update_login()
    except OSError as e:
        fail(f"cannot add the studio to the application menu: {e}")

    success(f"{TITLE} is in the application menu now")
    line(str(path))


@app.command(help="Take the studio out of the application menu.")
def remove() -> None:
    try:
        found = backend().remove()
        _update_login()
    except OSError as e:
        fail(f"cannot take the studio out of the application menu: {e}")

    if found:
        success(f"{TITLE} is no longer in the application menu")
    else:
        console.print("The studio was not in the application menu")
