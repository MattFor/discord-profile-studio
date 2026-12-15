import typer

from discord_profile_studio.cli import autostart as login
from discord_profile_studio.cli.console import fail, line, success, warning
from discord_profile_studio.cli.options import Command
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import StudioError

app = typer.Typer(no_args_is_help=True)


@app.command()
def run(favourite: str | None = typer.Option(None, "--favourite", "-f")) -> None:
    raise NotImplementedError


@app.command()
def status() -> None:
    raise NotImplementedError


@app.command(
    cls=Command,
    help=(
        "Start the studio hidden in the tray when you log in. Without a flag, print whether "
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
            login.apply(enable)
            settings.autostart = active = enable
            config.save(settings)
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
