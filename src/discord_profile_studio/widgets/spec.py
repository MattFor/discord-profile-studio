import json
import math
import re
import reprlib
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import replace
from typing import Any, NoReturn, cast
from urllib.parse import urlsplit

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models.widget import FieldType, Source, Surface, WidgetField

IMAGE_SCHEMES = ("https://", "http://")

# Discord's own stats, which have fixed names and go in "primary"; any other name is "dynamic"
_COUNTS = [
    f"{span}_{stat}"
    for span in ("total", "current_period")
    for stat in ("wins", "games", "kills", "assists", "deaths")
]
PRIMARY = {
    **dict.fromkeys(
        ("season", "rank_name", "highest_rank", "featured_played_character"), FieldType.TEXT
    ),
    **dict.fromkeys(
        ("rank_image", "highest_rank_image", "featured_played_character_image"), FieldType.IMAGE
    ),
    **dict.fromkeys(("playtime_hours", *_COUNTS), FieldType.NUMBER),
}

# The types of a dynamic value, and what each one holds
WIRE = {
    FieldType.TEXT: "a string",
    FieldType.NUMBER: "a number",
    FieldType.IMAGE: 'an object like {"url": "..."}',
}
SHAPE = 'expected {"data": {"dynamic": [...]}}'

# Discord's limits, from its Application Identity Profile reference
TEXT_LIMIT = 100
DYNAMIC_LIMIT = 30
SIZE_LIMIT = 10 * 1024

# Days, hours, minutes and seconds; the digits are capped so no input overflows
_DURATION = re.compile(
    "".join(rf"(?:(\d{{1,9}}(?:\.\d{{1,9}})?)\s*{unit}\s*)?" for unit in "dhms"),
    re.ASCII | re.IGNORECASE,
)
_UNITS = (86_400_000, 3_600_000, 60_000, 1_000)

# Data key -> an empty field of the type the widget shows there
type Spec = dict[str, WidgetField]


# Custom strings and assets are part of the layout, only user data needs a value
def spec(surfaces: Mapping[str, Surface]) -> Spec:
    found: Spec = {}

    for surface in surfaces.values():
        for slot in surface.slots.values():
            if slot.source is not Source.DATA:
                continue

            field = WidgetField(slot.value, slot.kind, optional=slot.fallback is not None)
            known = found.setdefault(slot.value, field)

            if known.kind.wire is not slot.kind.wire:
                msg = (
                    f"widget config: {slot.value!r} is shown as both "
                    f"{_word(known.kind)} and {_word(slot.kind)}"
                )
                raise WidgetError(msg)

            # One place without a fallback is enough to need a value
            known.optional = known.optional and field.optional

    return found


def fits(field: WidgetField, wanted: Spec) -> bool:
    need = wanted.get(field.name)

    return need is not None and need.kind.wire is field.kind.wire


def fit(fields: list[WidgetField], wanted: Spec) -> list[WidgetField]:
    # Later entries of the right type win, so a sample listed after stored values overrides them
    known = {field.name: field.value for field in fields if fits(field, wanted)}

    return [replace(need, value=known.get(name, "")) for name, need in wanted.items()]


def problems(fields: list[WidgetField], wanted: Spec) -> list[str]:
    given = {field.name: field for field in fields}
    found: list[str] = []

    for name, need in wanted.items():
        field = given.get(name)

        if len(name) > TEXT_LIMIT:
            found.append(f"{name[:20]}...: the name is longer than {TEXT_LIMIT} characters")
        elif field is None:
            if not need.optional:
                found.append(f"{name}: missing, the widget shows {_word(need.kind)} here")
        elif not fits(field, wanted):
            shows = f"the widget shows {_word(need.kind)}, this is {_word(field.kind)}"
            found.append(f"{name}: {shows}")
        elif (issue := problem(replace(need, value=field.value))) is not None:
            got = f", got {field.value!r}" if field.value.strip() else ""
            found.append(f"{name}: {issue}{got}")

    return found or _oversized(fit(fields, wanted))


# What is wrong with one value, the same words the CLI prints after the field name
def problem(field: WidgetField) -> str | None:
    value = field.value

    if not value.strip():
        return None if field.optional else "no value yet"

    match field.kind:
        case FieldType.TEXT:
            issue = f"longer than {TEXT_LIMIT} characters" if len(value) > TEXT_LIMIT else None
        case FieldType.NUMBER if field.name in _COUNTS:
            issue = None if isinstance(number(value), int) else "expected a whole number"
        case FieldType.NUMBER:
            issue = "expected a number" if number(value) is None else None
        case FieldType.DURATION:
            issue = "expected a duration like 6h 30m" if milliseconds(value) is None else None
        case FieldType.IMAGE:
            issue = None if image_url(value) else "expected an image URL"

    return issue


def image_url(value: str) -> bool:
    url = value.strip()

    # Half-typed values like "https://[" make urlsplit raise
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False

    return url.startswith(IMAGE_SCHEMES) and bool(host)


def number(text: str) -> int | float | None:
    try:
        value = float(text)
    except ValueError:
        return None

    # Digits past the range of a double read as infinity too, no client can show them
    if not math.isfinite(value):
        return None

    with suppress(ValueError):
        return int(text)

    return value


# A number is taken as milliseconds, which is what Discord stores
def milliseconds(text: str) -> int | float | None:
    plain = number(text)

    if plain is not None:
        return plain if plain >= 0 else None

    match = _DURATION.fullmatch(text.strip())

    if match is None or not any(match.groups()):
        return None

    parts = zip(match.groups(default="0"), _UNITS, strict=True)

    return round(sum(float(part) * unit for part, unit in parts))


# Everything in one request: Discord replaces the stored data as a whole. An empty optional field
# is left out, so the widget shows its fallback.
def to_payload(fields: list[WidgetField]) -> dict[str, Any]:
    primary: dict[str, object] = {}
    dynamic: list[dict[str, object]] = []

    for field in fields:
        if field.optional and not field.value.strip():
            continue

        if PRIMARY.get(field.name) is field.kind.wire:
            primary[field.name] = _wire(field)
        else:
            entry = {"name": field.name, "type": field.kind.wire.value, "value": _wire(field)}
            dynamic.append(entry)

    return {"data": {**({"primary": primary} if primary else {}), "dynamic": dynamic}}


def from_payload(data: object) -> list[WidgetField]:
    inner = cast("dict[str, object]", data).get("data") if type(data) is dict else None
    parts = cast("dict[str, object]", inner) if type(inner) is dict else {}
    primary, dynamic = parts.get("primary", {}), parts.get("dynamic", [])

    if not parts or type(primary) is not dict or type(dynamic) is not list:
        fail("sample data", SHAPE, cast("object", data))

    named = [
        _field({"name": name, "type": PRIMARY[name].value, "value": value}, f"data.primary.{name}")
        for name, value in cast("dict[str, object]", primary).items()
        if name in PRIMARY
    ]

    return named + [
        _field(item, f"data.dynamic[{i}]") for i, item in enumerate(cast("list[object]", dynamic))
    ]


# Checked only once every value is right, the size of a wrong one says nothing
def _oversized(fields: list[WidgetField]) -> list[str]:
    data = to_payload(fields)["data"]
    count = len(data["dynamic"])

    if count > DYNAMIC_LIMIT:
        return [f"{count} custom values, Discord takes at most {DYNAMIC_LIMIT}"]

    if len(json.dumps(data, ensure_ascii=False).encode()) > SIZE_LIMIT:
        return [f"the values are larger than {SIZE_LIMIT // 1024} KB together, shorten the URLs"]

    return []


def _wire(field: WidgetField) -> object:
    if field.kind is FieldType.NUMBER:
        value = number(field.value)

        if value is None:
            fail(field.name, "expected a number", field.value)

        return value

    if field.kind is FieldType.DURATION:
        value = milliseconds(field.value)

        if value is None:
            fail(field.name, "expected a duration like 6h 30m", field.value)

        return value

    if field.kind is FieldType.IMAGE:
        return {"url": field.value.strip()}

    return field.value


def _field(item: object, where: str) -> WidgetField:
    if type(item) is not dict:
        fail(where, "expected an object", item)

    entry = cast("dict[str, object]", item)
    name, code, value = entry.get("name"), entry.get("type"), entry.get("value")

    if type(name) is not str or not name.strip():
        fail(f"{where}.name", "expected a non-blank string", name)

    if type(code) is not int or code not in WIRE:
        fail(f"{where}.type", "expected 1 (text), 2 (number) or 3 (image)", code)

    kind = FieldType(code)

    if kind is FieldType.TEXT and type(value) is str:
        return WidgetField(name, kind, value)

    # bool is an int subclass, type() keeps true/false out
    if kind is FieldType.NUMBER and type(value) in {int, float}:
        return WidgetField(name, kind, str(value))

    url = cast("dict[str, object]", value).get("url") if type(value) is dict else None

    if kind is FieldType.IMAGE and type(url) is str:
        return WidgetField(name, kind, url)

    msg = f"{where}.value: expected {WIRE[kind]}, got {reprlib.repr(value)}"
    raise WidgetError(msg)


def _word(kind: FieldType) -> str:
    return {
        FieldType.TEXT: "text",
        FieldType.NUMBER: "a number",
        FieldType.IMAGE: "an image",
        FieldType.DURATION: "a duration",
    }[kind]


def fail(where: str, problem: str, value: object) -> NoReturn:
    msg = f"{where}: {problem}, got {reprlib.repr(value)}"
    raise WidgetError(msg)


# The fields a widget holds stand in for its config until Discord is asked
def layout(fields: list[WidgetField]) -> Spec:
    return {field.name: replace(field, value="") for field in fields}


# Digits only: the ID goes into Discord API paths, and every application ID is a snowflake.
# isdigit() alone lets through digits like "²" that no snowflake has.
def is_application_id(text: str) -> bool:
    return text.isascii() and text.isdigit()
