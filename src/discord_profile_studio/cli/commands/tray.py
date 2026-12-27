import typer

from discord_profile_studio.cli.commands import gui
from discord_profile_studio.cli.console import console, fail, line, success, warning
from discord_profile_studio.cli.options import Command
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.paths import lock_file
from discord_profile_studio.rpc.background import BackgroundPresence
from discord_profile_studio.system import login
from discord_profile_studio.system.single_instance import SingleInstance

app = typer.Typer(
    no_args_is_help=True,
    help="Keep the studio in the system tray and see what it is doing.",
)


@app.command(
    help="Open the studio hidden in the tray.\n\nA running studio gets the request instead."
)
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


# None when the lock cannot be read
def _studio_running() -> bool | None:
    try:
        return SingleInstance(lock_file()).held()
    except OSError:
        return None


@app.command(help="Show whether the studio is running and what the presence shows.")
def status() -> None:
    running = _studio_running()

    if running is None:
        studio = "Studio state is unknown"
    else:
        studio = "Studio is running" if running else "Studio is not running"

    presence = BackgroundPresence().status()

    if presence is None:
        shown = "no presence is running"
    else:
        link = "connected to Discord" if presence.connected else "waiting for Discord"
        shown = f"showing {', '.join(map(repr, presence.names))}, {link}"

    console.print(f"{studio}, {shown}", markup=False)


@app.command(
    cls=Command,
    help=(
        "Start the studio hidden in the tray at login. Without a flag, print whether "
        "it does. The login entry decides; when the stored setting differs, a warning says so."
    ),
)
def autostart(
    enable: bool | None = typer.Option(
        None,
        "--enable/--disable",
        help="Add or remove the login entry and store the autostart setting.",
        show_default=False,
    ),
) -> None:
    try:
        settings = config.load()

        if enable is None:
            active = login.registered()
        else:
            settings.autostart = active = enable
            login.apply(enable, lambda: config.save(settings))
    except StudioError as e:
        fail(str(e))

    if enable is not None:
        success(f"Autostart {'enabled' if active else 'disabled'}")
        return

    line("enabled" if active else "disabled")

    if settings.autostart != active:
        warning(
            f"the stored autostart setting is {str(settings.autostart).lower()}; "
            "run dps tray autostart --enable or --disable to make them agree"
        )
