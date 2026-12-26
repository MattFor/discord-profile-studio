from dataclasses import replace
from pathlib import Path
from typing import Any, override

import typer
from rich.markup import escape

from discord_profile_studio.auth.store import TokenStore
from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.cli.commands.auth import unlocked_store
from discord_profile_studio.cli.console import (
    ask,
    confirm,
    console,
    fail,
    line,
    print_json,
    success,
    table,
    warning,
)
from discord_profile_studio.cli.options import (
    APPLICATION_ID,
    BACKEND,
    FAVOURITE,
    JSON_OUTPUT,
    Command,
    complete_field,
)
from discord_profile_studio.core.exceptions import TokenNotFoundError
from discord_profile_studio.core.paths import favourites_file
from discord_profile_studio.models.favourite import Favourite
from discord_profile_studio.models.widget import Source, Widget
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.storage.serializers import widget_to_dict
from discord_profile_studio.widgets.api import (
    WidgetApi,
    authorize_url,
    check_ready,
    push_all,
    token_account,
)
from discord_profile_studio.widgets.config import WidgetConfig, read_file, to_surfaces
from discord_profile_studio.widgets.design import STAT_KINDS, Stat, design as make_design
from discord_profile_studio.widgets.spec import (
    fit,
    fits,
    layout,
    number,
    problems,
)

app = typer.Typer(
    no_args_is_help=True,
    help="Fill in and push the profile widgets of your apps.\n\n"
    "Each app's bot token is stored once and serves every favourite.",
)


# Lets -5 through as a value; without a negative number, unknown options are still refused
class _NumberCommand(Command):
    @override
    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        ctx.ignore_unknown_options = any(
            arg.startswith("-") and number(arg) is not None for arg in args
        )
        return super().parse_args(ctx, args)


def _repository() -> FavouriteRepository:
    return FavouriteRepository(favourites_file())


def _api(store: TokenStore, application_id: str) -> WidgetApi:
    try:
        return WidgetApi(store.get(token_account(application_id)))
    except TokenNotFoundError:
        fail(f"no bot token for application {application_id}, store one with: dps widget token")


def _widget(favourite: Favourite, application_id: str) -> Widget:
    widget = next((w for w in favourite.widgets if w.application_id == application_id), None)

    if widget is None:
        fail(f"{favourite.name!r} has no widget for application {application_id}")

    return widget


# The parts of the widget that show a field, by Discord's names: "widget top", "mini profile"
def _places(config: WidgetConfig, name: str) -> list[str]:
    return [
        key.replace("_", " ")
        for key, surface in config.surfaces.items()
        if any(slot.source is Source.DATA and slot.value == name for slot in surface.slots.values())
    ]


def _label(widget: Widget) -> str:
    return widget.name or f"Widget {widget.application_id}"


@app.command(
    cls=Command,
    help="Store the bot token of a widget's app, after Discord confirms it. "
    "It is asked for, never taken from the command line.",
)
def token(backend: str | None = BACKEND) -> None:
    store = unlocked_store(backend, create=True)
    secret = ask("Bot token of the widget's application", secret=True).strip()

    if not secret:
        fail("the bot token is blank")

    bot = Token(kind=TokenKind.BOT, access_token=secret)
    application = WidgetApi(bot).application()

    store.set(token_account(application.id), bot)

    success(f"Stored the bot token for {application.name} ({application.id}) in {store.name}")
    console.print("If you have not yet, authorize the app for your account once:")
    line(authorize_url(application.id))


@app.command(
    cls=Command,
    help="Forget the stored bot token of an app. Every favourite with its widget uses it.",
)
def forget(application_id: str = APPLICATION_ID, backend: str | None = BACKEND) -> None:
    store = unlocked_store(backend)

    try:
        store.delete(token_account(application_id))
    except TokenNotFoundError:
        line(f"No bot token is stored for application {application_id}")
        return

    success(f"Forgot the bot token of application {application_id}")


@app.command(
    cls=Command,
    help="Show the user data that the widget's config on Discord asks for. Needs its bot token.",
)
def show(
    application_id: str = APPLICATION_ID,
    backend: str | None = BACKEND,
    as_json: bool = JSON_OUTPUT,
) -> None:
    config = _api(unlocked_store(backend), application_id).config(application_id)

    if as_json:
        fields = {name: field.kind.name.lower() for name, field in config.fields.items()}
        print_json(
            {
                "application_id": application_id,
                "config_id": config.id,
                "status": config.status,
                "draft": config.draft,
                "fields": fields,
                "optional": [name for name, field in config.fields.items() if field.optional],
                "layouts": {name: part.layout for name, part in config.surfaces.items()},
            },
        )
        return

    if config.draft:
        console.print("This widget config is a draft, only the app's developers can see it")

    if not config.fields:
        console.print("The widget shows no user data, there is nothing to fill in")
        return

    listing = table(f"User data of {application_id}", ["Name", "Type", "Shown in"])

    for name, field in config.fields.items():
        kind = field.kind.name.lower() + (", optional" if field.optional else "")
        listing.add_row(escape(name), kind, ", ".join(_places(config, name)))

    console.print(listing)


@app.command(
    "list",
    cls=Command,
    help="List the widgets of a favourite.\n\nThey come in profile order, with their values.",
)
def list_widgets(favourite: str = FAVOURITE, as_json: bool = JSON_OUTPUT) -> None:
    stored = _repository().get(favourite)

    if as_json:
        print_json([widget_to_dict(widget) for widget in stored.widgets])
        return

    if not stored.widgets:
        line(f"{favourite!r} has no widgets, add one with: dps widget add")
        return

    for position, widget in enumerate(stored.widgets, start=1):
        listing = table(
            f"{position}. {_label(widget)} ({widget.application_id})",
            ["Field", "Type", "Value"],
        )

        for field in widget.fields:
            listing.add_row(escape(field.name), field.kind.name.lower(), escape(field.value))

        console.print(listing)

        _list_problems(widget)


@app.command(
    cls=Command,
    help="Add an app's widget to a favourite.\n\n"
    "The fields come from its config on Discord. Adding it again refreshes the fields "
    "and keeps the values that still fit.",
)
def add(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    config: Path | None = typer.Option(
        None,
        "--config",
        metavar="FILE",
        help="Take the fields from this file instead of Discord: the widget config that the "
        "Developer Portal copies to the clipboard.",
    ),
    sample: Path | None = typer.Option(
        None,
        "--sample",
        metavar="FILE",
        help='Sample data, JSON like {"data": {"dynamic": [...]}}; '
        "the values that fit the fields are filled in.",
    ),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="Take the fields from --sample instead of Discord; dps widget push checks them.",
    ),
    backend: str | None = BACKEND,
) -> None:
    if offline and sample is None and config is None:
        msg = "takes the fields from --sample FILE or --config FILE"
        raise typer.BadParameter(msg, param_hint="'--offline'")

    repository = _repository()
    repository.get(favourite)
    mistaken, given = read_file(sample) if sample else (None, [])
    wanted, name, icon = read_file(config)[0] if config else None, "", ""

    if mistaken is not None:
        fail(f"{sample}: a widget config, use --config for it")

    if config and wanted is None:
        fail(f"{config}: not a widget config, use --sample for sample data")

    if wanted is not None:
        name = wanted.name
    elif not offline:
        api = _api(unlocked_store(backend), application_id)
        wanted = api.config(application_id)
        application = api.application()
        name, icon = application.name, application.icon

    # Read again after the prompts and requests, so edits made meanwhile are kept
    stored = repository.get(favourite)
    current = next((w for w in stored.widgets if w.application_id == application_id), None)
    held = current or Widget(application_id)

    if wanted is None:
        # Later entries win in fit, so the sample's values replace the stored ones
        fields = fit([*held.fields, *given], layout(held.fields if current else given))
        widget = replace(held, fields=fields)
    else:
        named = replace(held, name=name or held.name, icon=icon or held.icon)
        widget = wanted.applied(named, given)

    dropped = _dropped(held, widget)

    if current is None:
        stored.widgets.append(widget)
    else:
        stored.widgets[stored.widgets.index(current)] = widget

    repository.update(stored)
    success(f"{'Updated' if current else 'Added'} {_label(widget)} on {favourite!r}")

    if dropped:
        warning(f"dropped stored values that no longer fit the config: {dropped}")

    _list_problems(widget)


def _dropped(held: Widget, widget: Widget) -> str:
    wanted = layout(widget.fields)

    return ", ".join(
        field.name for field in held.fields if field.value.strip() and not fits(field, wanted)
    )


def _list_problems(widget: Widget) -> None:
    for problem in problems(widget.fields, layout(widget.fields)):
        console.print(f"  {escape(problem)}")


# "Wins:number", a number when no type is given; the label itself can hold a colon
def _stat(text: str) -> Stat:
    kinds = {kind.name.lower(): kind for kind in STAT_KINDS}
    label, colon, kind = text.rpartition(":")

    if not colon:
        return text, kinds["number"]

    if kind.strip().lower() not in kinds:
        msg = f"{text!r} needs a type after the colon: {', '.join(kinds)}"
        raise typer.BadParameter(msg, param_hint="'--stat'")

    return label, kinds[kind.strip().lower()]


@app.command(
    cls=Command,
    help="Design an app's widget and add it to a favourite.\n\n"
    "The top shows a title, a subtitle and a picture. Below come up to six statistics, or a "
    "progress bar without any. Nothing is sent: dps widget layout puts the design on Discord.",
)
def design(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    name: str = typer.Option("", "--name", help="Name of the widget.", show_default=False),
    stat: list[str] = typer.Option(
        [],
        "--stat",
        metavar="LABEL:TYPE",
        help="A statistic, like Wins:number or Playtime:duration. The type is text, number or "
        "duration. Give it once for each statistic.",
        show_default=False,
    ),
) -> None:
    surfaces = make_design([_stat(text) for text in stat])
    repository = _repository()
    stored = repository.get(favourite)
    current = next((w for w in stored.widgets if w.application_id == application_id), None)
    held = current or Widget(application_id)
    named = replace(held, name=name.strip() or held.name)
    widget = WidgetConfig(surfaces=surfaces).applied(named, [])
    dropped = _dropped(held, widget)

    if current is None:
        stored.widgets.append(widget)
    else:
        stored.widgets[stored.widgets.index(current)] = widget

    repository.update(stored)
    success(f"{'Changed' if current else 'Added'} the design of {_label(widget)} on {favourite!r}")

    if dropped:
        warning(f"dropped stored values that the design has no place for: {dropped}")

    _list_problems(widget)


@app.command(
    "layout",
    cls=Command,
    help="Send the layout of a widget to Discord.\n\n"
    "Discord keeps it as a draft until it is published. The command asks before it replaces "
    "another layout.",
)
def layout_(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    publish: bool = typer.Option(
        False, "--publish", help="Publish the layout too, so other people see the widget."
    ),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Replace a layout on Discord without asking for confirmation."
    ),
    backend: str | None = BACKEND,
) -> None:
    widget = _widget(_repository().get(favourite), application_id)
    # Checked first, so a layout that cannot be sent never asks for the store passphrase
    to_surfaces(widget.surfaces)
    api = _api(unlocked_store(backend), application_id)
    known = api.found(application_id)

    if known is not None and known.surfaces == widget.surfaces:
        line(f"Discord already has this layout of {_label(widget)}")
    else:
        if known is not None and not yes:
            state = "draft" if known.draft else "published"

            if not confirm(f"Replace the {state} layout that Discord has for {_label(widget)}?"):
                line("Nothing was sent")
                return

        api.send_layout(widget, known)
        success(f"Sent the layout of {_label(widget)} to Discord")

    if publish:
        success(f"Published the layout {api.publish(application_id)}")


@app.command(
    cls=Command,
    help="Fill in the values that Discord stores for an app's widget.\n\n"
    "They replace the values in the favourite, fields that Discord has no value for stay.",
)
def pull(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    backend: str | None = BACKEND,
) -> None:
    repository = _repository()
    _widget(repository.get(favourite), application_id)
    found = _api(unlocked_store(backend), application_id).stored(application_id)

    # Read again after the prompt and the requests, so edits made meanwhile are kept
    stored = repository.get(favourite)
    widget = _widget(stored, application_id)
    wanted = layout(widget.fields)
    count = len({field.name for field in found if fits(field, wanted)})

    if not count:
        line(f"Discord stores no values for {_label(widget)}")
        return

    widget.fields = fit([*widget.fields, *found], wanted)
    repository.update(stored)
    success(f"Filled in {count} value(s) of {_label(widget)} on {favourite!r}")
    _list_problems(widget)


@app.command(
    "set",
    cls=_NumberCommand,
    help="Set the value of one field of a widget. It is checked against the field's type.",
)
def set_(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    name: str = typer.Argument(
        ...,
        metavar="FIELD",
        help="Name of the field, as dps widget list shows it.",
        autocompletion=complete_field,
        show_default=False,
    ),
    value: str = typer.Argument(
        ...,
        metavar="VALUE",
        help="New value: text, a number, a duration like 6h 30m, or an http(s) image URL, "
        "by the field's type.",
        show_default=False,
    ),
) -> None:
    repository = _repository()
    stored = repository.get(favourite)
    widget = _widget(stored, application_id)
    field = next((field for field in widget.fields if field.name == name), None)

    if field is None:
        names = ", ".join(field.name for field in widget.fields) or "none"
        fail(f"{_label(widget)} has no field {name!r}, it has: {names}")

    issues = problems([replace(field, value=value)], layout([field]))

    if issues:
        fail(issues[0])

    field.value = value
    repository.update(stored)

    success(f"Set {name!r} on {_label(widget)}")


@app.command(
    cls=Command,
    help="Move a widget to another place in a favourite. The order is the order on the profile.",
)
def move(
    favourite: str = FAVOURITE,
    application_id: str = APPLICATION_ID,
    position: int = typer.Argument(
        ...,
        metavar="POSITION",
        min=1,
        help="New place of the widget, 1 for the first.",
        show_default=False,
    ),
) -> None:
    repository = _repository()
    stored = repository.get(favourite)
    widget = _widget(stored, application_id)
    count = len(stored.widgets)

    if position > count:
        fail(f"{favourite!r} has {count} widget(s), the position goes up to {count}")

    stored.widgets.remove(widget)
    stored.widgets.insert(position - 1, widget)
    repository.update(stored)

    success(f"Moved {_label(widget)} to position {position} on {favourite!r}")


@app.command(cls=Command, help="Remove an app's widget from a favourite.")
def remove(favourite: str = FAVOURITE, application_id: str = APPLICATION_ID) -> None:
    repository = _repository()
    stored = repository.get(favourite)

    stored.widgets.remove(_widget(stored, application_id))
    repository.update(stored)

    success(f"Removed the widget for {application_id} from {favourite!r}")


@app.command(
    cls=Command,
    help="Push the widget values of a favourite to your profile. "
    "Nothing is sent while a value is missing or wrong.",
)
def push(favourite: str = FAVOURITE, backend: str | None = BACKEND) -> None:
    stored = _repository().get(favourite)

    if not stored.widgets:
        fail(f"{favourite!r} has no widgets, add one with: dps widget add")

    # Checked first, so a wrong value never asks for the store passphrase or reaches Discord
    check_ready((widget, layout(widget.fields)) for widget in stored.widgets)

    store = unlocked_store(backend)

    push_all(stored.widgets, lambda application_id: _api(store, application_id))

    for widget in stored.widgets:
        success(f"Pushed {_label(widget)}")
