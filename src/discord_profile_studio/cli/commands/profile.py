from pathlib import Path

import typer
from rich.markup import escape

from discord_profile_studio.cli.commands.favourites import open_favourite, repository
from discord_profile_studio.cli.console import console, error, fail, print_json, success
from discord_profile_studio.cli.options import JSON_OUTPUT, NAME, Command
from discord_profile_studio.core.validation import validate_profile
from discord_profile_studio.models.profile import CAPTIONS, PICTURES, Profile
from discord_profile_studio.storage import pictures
from discord_profile_studio.storage.serializers import profile_to_dict
from discord_profile_studio.system.discord_app import PROFILE_PLACE, open_profile_settings

app = typer.Typer(
    no_args_is_help=True,
    help="Keep the name, pictures and texts of a profile.\n\n"
    "They are part of a favourite. Discord lets no program change them, so they are pasted into "
    "its settings by hand.",
)


def _text(name: str, description: str) -> str | None:
    option = f"--{name}"
    return typer.Option(None, option, metavar="TEXT", help=description, show_default=False)


def _colour(name: str, description: str) -> str | None:
    option = f"--{name}"
    return typer.Option(None, option, metavar="#RRGGBB", help=description, show_default=False)


def _picture(name: str) -> str | None:
    return typer.Option(
        None,
        f"--{name}",
        metavar="FILE",
        help="PNG, JPEG, GIF or WebP. A copy is kept.",
        show_default=False,
    )


# Each value as Discord needs it: a picture as the path of its copy
def values(profile: Profile) -> dict[str, str]:
    filled = profile_to_dict(profile)
    return {
        name: str(pictures.find(filled[name]) or "") if name in PICTURES else filled[name]
        for name in CAPTIONS
        if name in filled
    }


@app.command(cls=Command, help="Print the profile of a favourite.")
def show(name: str = NAME, as_json: bool = JSON_OUTPUT) -> None:
    found = values(repository().get(name).profile)

    if as_json:
        print_json(found)
        return

    if not found:
        console.print(f"{escape(name)} has no profile yet")

    for key, value in found.items():
        console.print(f"[bold]{CAPTIONS[key]}[/bold]\n{escape(value or 'The picture is gone')}\n")


@app.command(
    "set",
    cls=Command,
    help="Change the profile of a saved or a new favourite. "
    "Options left out keep the stored values, an empty one removes its value.",
)
def set_(
    name: str = NAME,
    display_name: str | None = _text("display-name", "Up to 32 characters."),
    pronouns: str | None = _text("pronouns", "Up to 40 characters."),
    about: str | None = _text("about", "The text under About Me, up to 190 characters."),
    status: str | None = _text("status", "The custom status, up to 128 characters."),
    avatar: str | None = _picture("avatar"),
    banner: str | None = _picture("banner"),
    banner_color: str | None = _colour("banner-colour", "The banner without a picture."),
    primary_color: str | None = _colour("primary-colour", "First colour of the theme."),
    accent_color: str | None = _colour("accent-colour", "Second colour of the theme."),
    extras: str | None = _text("extras", "Decoration, effect and nameplate, as a reminder."),
) -> None:
    favourite, store = open_favourite(repository(), name)
    asked = {
        "display_name": display_name,
        "pronouns": pronouns,
        "about": about,
        "status": status,
        "banner_color": banner_color,
        "primary_color": primary_color,
        "accent_color": accent_color,
        "extras": extras,
    }
    given = {key: value for key, value in asked.items() if value is not None}

    for key, value in given.items():
        setattr(favourite.profile, key, value)

    problems = validate_profile(favourite.profile)

    if wrong := [f"{CAPTIONS[key]}: {problems[key]}" for key in given if key in problems]:
        for message in wrong:
            error(message)

        raise typer.Exit(1)

    # Kept only once everything else is right
    for key, path in (("avatar", avatar), ("banner", banner)):
        if path is not None:
            setattr(favourite.profile, key, pictures.keep(Path(path).expanduser()) if path else "")

    store(favourite)
    success(f"Saved {favourite.name!r}")


@app.command("open", cls=Command, help="Open the profile settings of the Discord app.")
def open_() -> None:
    if not open_profile_settings():
        fail(f"no Discord app takes links here. The settings are in Discord: {PROFILE_PLACE}")
