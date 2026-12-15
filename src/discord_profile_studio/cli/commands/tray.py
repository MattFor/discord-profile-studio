import typer

from discord_profile_studio.cli.commands import gui
from discord_profile_studio.cli.console import console
from discord_profile_studio.core.paths import lock_file
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.system.single_instance import SingleInstance

app = typer.Typer(
    no_args_is_help=True,
    help="Keep the studio in the system tray and see what it is doing.",
)


@app.command(help="Open the studio hidden in the tray, or hand off to a running one.")
def run(
    favourite: str | None = typer.Option(
        None,
        "--favourite",
        "-f",
        metavar="NAME",
        help="Favourite to load when the studio starts.",
    ),
) -> None:
    gui.launch(favourite=favourite, minimized=True, tray=True)


def _studio_running() -> bool:
    guard = SingleInstance(lock_file())

    if not guard.acquire():
        return True

    guard.release()
    return False


@app.command(help="Show whether the studio is running and what the presence shows.")
def status() -> None:
    studio = "running" if _studio_running() else "not running"
    presence = BackgroundPresence().status()

    if presence is None:
        shown = "no presence is running"
    else:
        link = "connected to Discord" if presence.connected else "waiting for Discord"
        shown = f"showing {presence.name!r}, {link}"

    console.print(f"Studio is {studio}, {shown}", markup=False)


@app.command()
def autostart(enable: bool = typer.Option(True, "--enable/--disable")) -> None:
    raise NotImplementedError
