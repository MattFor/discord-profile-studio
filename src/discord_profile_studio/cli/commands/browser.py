import typer

from discord_profile_studio.browser import manifest
from discord_profile_studio.cli.console import console, line, success

app = typer.Typer(
    no_args_is_help=True,
    help="Let the browser extension show what a site plays. For Firefox, Chrome and their forks.",
)


@app.command(help="Allow the extension to start dps for this user.")
def install() -> None:
    paths = manifest.install()
    success("The browser extension can show presences now")

    for path in paths:
        line(str(path))


@app.command(help="Take that permission back.")
def remove() -> None:
    if manifest.remove():
        success("The browser extension can no longer show presences")
    else:
        console.print("The browser extension was not set up")
