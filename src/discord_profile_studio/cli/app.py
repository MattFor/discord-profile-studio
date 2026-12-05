import errno
import importlib
import pkgutil
from typing import Any, override

import typer
from typer.core import TyperGroup

# A from-import here goes through cli/__init__ and forms an import cycle
import discord_profile_studio.cli.commands as commands  # noqa: PLR0402
from discord_profile_studio import __version__
from discord_profile_studio.cli.console import describe, fail, line, safe_streams
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.logging import get, setup

PROG = "dps"


# Every command's StudioError or plain OS error ends as one error line and exit 1, not a trace
class _Group(TyperGroup):
    @override
    def invoke(self, ctx: Any) -> Any:
        try:
            return super().invoke(ctx)
        except StudioError as e:
            fail(str(e))
        except OSError as e:
            if e.errno == errno.EPIPE:
                raise  # The reader of a pipe went away, the CLI layer below exits quietly

            fail(describe(e))
        except UnicodeDecodeError as e:
            fail(describe(e))
        except NotImplementedError:
            fail("this command is not available yet")


app = typer.Typer(
    name=PROG,
    help="Discord Profile Studio: design Rich Presence and profile widgets, keep them as "
    "favourites and show them on your Discord profile.",
    epilog="Run dps COMMAND --help for the options of a command.",
    cls=_Group,
    no_args_is_help=True,
    add_completion=True,
    rich_markup_mode=None,
)

log = get(__name__)

COMMAND_NAMES = {
    "widgets": "widget",
    "favourites": "fav",
}

# One-liners for the groups whose modules do not set their own help yet
GROUP_HELP = {
    "gui": "Open the studio window, or bring a running one to the front.",
    "tray": "Keep the studio in the system tray. Not available yet.",
}


def _has_help(group: typer.Typer) -> bool:
    callback = group.registered_callback
    texts: list[object] = [group.info.help]

    if callback is not None:
        texts += [callback.help, callback.callback.__doc__ if callback.callback else None]

    return any(isinstance(text, str) and text for text in texts)


# Dynamic module loading
for module_info in pkgutil.iter_modules(commands.__path__):
    module_name = module_info.name

    if module_name.startswith("_"):
        continue

    module = importlib.import_module(f"{commands.__name__}.{module_name}")

    if not hasattr(module, "app"):
        continue

    command_name = COMMAND_NAMES.get(module_name, module_name)

    if command_name in GROUP_HELP and not _has_help(module.app):
        app.add_typer(module.app, name=command_name, help=GROUP_HELP[command_name])
    else:
        app.add_typer(module.app, name=command_name)


def _print_version(value: bool) -> None:
    if value:
        line(f"{PROG} {__version__}")
        raise typer.Exit


@app.callback()
def root(
    ctx: typer.Context,
    verbose: int = typer.Option(
        0,
        "--verbose",
        "-v",
        count=True,
        show_default=False,
        help="Log what happens to stderr; -vv logs debug detail too.",
    ),
    _version: bool = typer.Option(
        False,
        "--version",
        is_eager=True,
        callback=_print_version,
        help="Print the version and exit.",
    ),
) -> None:
    setup(verbose=verbose)

    if ctx.invoked_subcommand:
        log.info("running command: %s", ctx.invoked_subcommand)
    else:
        log.info("running dps")


def main() -> None:
    safe_streams()
    app(prog_name=PROG)
