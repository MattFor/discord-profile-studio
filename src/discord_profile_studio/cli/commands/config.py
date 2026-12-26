import typer

from discord_profile_studio.auth.store import canonical
from discord_profile_studio.cli import autostart as login
from discord_profile_studio.cli.console import fail, line, print_json, success
from discord_profile_studio.cli.options import Command
from discord_profile_studio.core import config
from discord_profile_studio.core.color import to_int
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.paths import settings_file

app = typer.Typer(
    no_args_is_help=True,
    help="Show and change the settings that the window and the CLI share.",
)

BOOLEANS: dict[str, bool] = dict.fromkeys(("true", "yes", "on", "1"), True)
BOOLEANS.update(dict.fromkeys(("false", "no", "off", "0"), False))


def _parse(key: str, value: str, like: object) -> object:
    if isinstance(like, bool):
        if value.lower() not in BOOLEANS:
            fail(f"{key} takes true or false, got {value!r}")

        return BOOLEANS[value.lower()]

    if isinstance(like, int):
        try:
            return int(value)
        except ValueError:
            fail(f"{key} takes a whole number, got {value!r}")

    # Empty goes back to the accent of the theme
    if key == "accent":
        return f"#{to_int(value):06x}" if value.strip() else ""

    return canonical(value) if key == "token_backend" else value


def _complete_key(incomplete: str) -> list[str]:
    return [key for key in config.to_dict(config.defaults()) if key.startswith(incomplete)]


@app.command(cls=Command, help="Print the settings as JSON, defaults included.")
def show() -> None:
    try:
        settings = config.load()
    except StudioError as e:
        fail(str(e))

    print_json(config.to_dict(settings))


@app.command(
    "set",
    cls=Command,
    help=(
        "Change one setting. Switches take true or false (also yes/no, on/off, 1/0). "
        "Setting autostart also adds or removes the login entry, as dps tray autostart does."
    ),
)
def set_(
    key: str = typer.Argument(
        ...,
        metavar="KEY",
        help="Name of the setting, as dps config show prints it.",
        autocompletion=_complete_key,
        show_default=False,
    ),
    value: str = typer.Argument(
        ...,
        metavar="VALUE",
        help="New value: true or false, a whole number, or text, by the setting.",
        show_default=False,
    ),
) -> None:
    try:
        current = config.to_dict(config.load())

        if key not in current:
            fail(f"unknown setting {key!r}, expected one of: {', '.join(current)}")

        current[key] = _parse(key, value, current[key])
        updated = config.from_dict(current)

        if key == "autostart":
            login.apply(updated.autostart, lambda: config.save(updated))
        else:
            config.save(updated)
    except StudioError as e:
        fail(str(e))

    success(f"Set {key} to {current[key]!r}")


@app.command(cls=Command, help="Print the path of the settings file.")
def path() -> None:
    line(str(settings_file()))
