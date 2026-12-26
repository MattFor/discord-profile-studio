import re
from collections.abc import Iterator
from urllib.parse import urlsplit

from discord_profile_studio.core.color import to_int
from discord_profile_studio.core.exceptions import ValidationError
from discord_profile_studio.core.language import tr
from discord_profile_studio.models.presence import (
    Asset,
    Button,
    Party,
    Presence,
    TimestampMode,
    Timestamps,
)
from discord_profile_studio.models.profile import Profile

# Documented by Discord
MAX_BUTTONS = 2
MAX_BUTTON_LABEL = 32
MAX_BUTTON_URL = 512

# Assumed, Discord does not document these
MIN_TEXT = 2
MAX_TEXT = 128
MAX_IMAGE_KEY = 256
MAX_URL = 256

URL_SCHEMES = ("http://", "https://")

# What the profile settings of Discord take
PROFILE_LIMITS = {"display_name": 32, "pronouns": 40, "about": 190, "status": 128}
COLOURS = ("banner_color", "primary_color", "accent_color")


# Field path -> what to fix, in form order
def validate_presence(presence: Presence) -> dict[str, str]:
    found = {
        "client_id": validate_client_id(presence.client_id),
        "name": _text(presence.name),
        "details": _text(presence.details),
        "details_url": _url(presence.details_url),
        "state": _text(presence.state),
        "state_url": _url(presence.state_url),
        **_image("large_image", presence.large_image),
        **_image("small_image", presence.small_image),
        "party": _party(presence.party),
        "timestamps": _timestamps(presence.timestamps),
        "when.start": _clock(presence.when.start),
        "when.end": _clock(presence.when.end),
        **dict(_buttons(presence.buttons)),
    }

    return {path: problem for path, problem in found.items() if problem is not None}


def validate_profile(profile: Profile) -> dict[str, str]:
    found = {
        name: _longer(getattr(profile, name), limit) for name, limit in PROFILE_LIMITS.items()
    } | {name: _colour(getattr(profile, name)) for name in COLOURS}

    return {path: problem for path, problem in found.items() if problem is not None}


def _clock(value: str) -> str | None:
    if not value or re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value):
        return None

    return tr("write a time of day as HH:MM")


def _colour(value: str) -> str | None:
    if not value:
        return None

    try:
        to_int(value)
    except ValidationError:
        return tr("write a colour as #RRGGBB")

    return None


def validate_client_id(client_id: str) -> str | None:
    if not client_id:
        return tr("enter the client ID of an application")

    # str.isdigit() would also accept characters like "²"
    if re.fullmatch(r"[0-9]{17,20}", client_id) is None:
        return tr("expected 17 to 20 digits")

    return None


def _text(value: str) -> str | None:
    if value and len(value) < MIN_TEXT:
        return tr("use at least {count} characters", count=MIN_TEXT)

    return _longer(value, MAX_TEXT)


def _url(value: str, limit: int = MAX_URL) -> str | None:
    if value and not _is_web_url(value):
        return tr("expected a link starting with http:// or https://")

    return _longer(value, limit)


def _longer(value: str, limit: int) -> str | None:
    if len(value) <= limit:
        return None

    return tr("use at most {limit} characters, now {count}", limit=limit, count=len(value))


def _is_web_url(value: str) -> bool:
    # Half-typed values like "https://[" make urlsplit raise
    try:
        host = urlsplit(value).hostname
    except ValueError:
        return False

    return value.startswith(URL_SCHEMES) and bool(host) and re.search(r"\s", value) is None


def _image(path: str, image: Asset) -> dict[str, str | None]:
    key = image.key

    return {
        f"{path}.key": _url(key, MAX_IMAGE_KEY) if "://" in key else _longer(key, MAX_IMAGE_KEY),
        f"{path}.text": _text(image.text),
        f"{path}.url": _url(image.url),
    }


def _party(party: Party) -> str | None:
    if party.size < 0 or party.maximum < 0:
        return tr("use numbers that are not negative")

    if party.size and not party.maximum:
        return tr("set the maximum too")

    if party.size > party.maximum:
        return tr("set a size that is not above the maximum")

    return None


def _timestamps(timestamps: Timestamps) -> str | None:
    if timestamps.mode is not TimestampMode.CUSTOM:
        return None

    start, end = timestamps.start, timestamps.end

    if start is None and end is None:
        return tr("set a start or an end")

    if start is not None and end is not None and end <= start:
        return tr("set an end later than the start")

    return None


def _buttons(buttons: list[Button]) -> Iterator[tuple[str, str | None]]:
    filled = [(i, button) for i, button in enumerate(buttons) if button.label or button.url]

    if len(filled) > MAX_BUTTONS:
        text = tr("keep at most {limit} buttons, now {count}", limit=MAX_BUTTONS, count=len(filled))
        yield "buttons", text

    for i, button in filled:
        label, url = button.label, button.url
        yield (
            f"buttons.{i}.label",
            _longer(label, MAX_BUTTON_LABEL) if label else tr("enter a label"),
        )
        yield f"buttons.{i}.url", _url(url, MAX_BUTTON_URL) if url else tr("enter a link")
