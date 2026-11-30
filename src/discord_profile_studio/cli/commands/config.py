import typer

from discord_profile_studio.auth.store import canonical
from discord_profile_studio.cli.console import console, fail, success
from discord_profile_studio.core import config
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.paths import settings_file

app = typer.Typer(no_args_is_help=True)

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

    return canonical(value) if key == "token_backend" else value


@app.command()
def show() -> None:
    try:
        settings = config.load()
    except StudioError as e:
        fail(str(e))

    console.print_json(data=config.to_dict(settings))


@app.command("set")
def set_(key: str, value: str) -> None:
    try:
        current = config.to_dict(config.load())

        if key not in current:
            fail(f"unknown setting {key!r}, expected one of: {', '.join(current)}")

        current[key] = _parse(key, value, current[key])
        config.save(config.from_dict(current))
    except StudioError as e:
        fail(str(e))

    success(f"Set {key} to {current[key]!r}")


@app.command()
def path() -> None:
    console.print(str(settings_file()), soft_wrap=True, markup=False)
