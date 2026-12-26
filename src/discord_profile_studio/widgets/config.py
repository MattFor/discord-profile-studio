import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models.widget import (
    FieldType,
    Slot,
    Source,
    Surface,
    Widget,
    WidgetField,
)
from discord_profile_studio.widgets.spec import Spec, fail, fit, from_payload, spec

ASSET_CDN = "https://cdn.discordapp.com/app-assets"
PUBLISHED = "published"
PRESENTATIONS = {
    "text": FieldType.TEXT,
    "image": FieldType.IMAGE,
    "duration": FieldType.DURATION,
} | dict.fromkeys(("number", "integer", "decimal", "double", "float"), FieldType.NUMBER)
FILE_SHAPES = 'expected a copied widget config or sample data like {"data": {"dynamic": [...]}}'


@dataclass(slots=True, frozen=True)
class WidgetConfig:
    id: str = ""
    status: str = ""
    name: str = ""
    surfaces: dict[str, Surface] = field(default_factory=dict)

    @property
    def draft(self) -> bool:
        return self.status == "draft"

    @property
    def fields(self) -> Spec:
        return spec(self.surfaces)

    # The widget with this layout, and the values that still fit it. A layout without fields is
    # most likely a draft that lost its parts, so it never takes stored values with it
    def applied(self, widget: Widget, sample: list[WidgetField]) -> Widget:
        fields = fit([*widget.fields, *sample], self.fields)
        stored = ", ".join(entry.name for entry in widget.fields if entry.value.strip())

        if stored and not fields:
            msg = (
                f"the widget config of {widget.application_id} has no data fields, updating would "
                f"delete the stored values of: {stored}; to drop them, remove the widget"
            )
            raise WidgetError(msg)

        return Widget(widget.application_id, widget.name, fields, widget.icon, self.surfaces)


# An app can hold several configs, other people see the published one
def choose(data: object) -> dict[str, object] | None:
    entries = cast("list[object]", data) if type(data) is list else [data]
    configs = [cast("dict[str, object]", entry) for entry in entries if type(entry) is dict]

    return next(
        (config for config in configs if config.get("status") == PUBLISHED),
        configs[0] if configs else None,
    )


def read_config(config: dict[str, object], application_id: str = "") -> WidgetConfig:
    assets = _assets(config.get("resolved_assets"), application_id)

    return WidgetConfig(
        id=str(config.get("config_id", "")),
        status=str(config.get("status", "")),
        name=str(config.get("display_name", "")),
        surfaces={
            key: _surface(raw, f"surfaces.{key}", assets)
            for key, raw in _map(config.get("surfaces"), "surfaces").items()
        },
    )


# The surfaces as Discord takes them, the reverse of read_config
def to_surfaces(surfaces: dict[str, Surface]) -> dict[str, object]:
    if not surfaces:
        msg = "the widget has no layout, design one or add its config from a file"
        raise WidgetError(msg)

    found: dict[str, object] = {}

    for key, surface in surfaces.items():
        components: dict[str, dict[str, dict[str, object]]] = {}

        for place, slot in surface.slots.items():
            component, _, role = place.partition(".")
            components.setdefault(component, {"fields": {}})["fields"][role] = _entry(slot)

        found[key] = {"layout": surface.layout, "components": components}

    return found


def _entry(slot: Slot) -> dict[str, object]:
    # read_config puts the address of the image in place of its key, which cannot be undone
    if slot.source is Source.ASSET and "://" in slot.value:
        msg = "the layout shows images stored in the Developer Portal, change it there"
        raise WidgetError(msg)

    entry: dict[str, object] = {
        "value_type": slot.source.value,
        "presentation_type": slot.kind.name.lower(),
        "value": slot.value,
    }

    return entry if slot.fallback is None else {**entry, "fallback": _entry(slot.fallback)}


# What the Developer Portal copies or generates: a widget config, or sample data for one.
# The file can come from anybody, so whatever is wrong with it ends in a message
def read_file(path: Path) -> tuple[WidgetConfig | None, list[WidgetField]]:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8-sig"))
        # Half of a surrogate pair can be written in JSON, but not be saved or sent
        json.dumps(data, ensure_ascii=False).encode()
    except (OSError, UnicodeError) as e:
        msg = f"cannot read {path.name}: {e}"
        raise WidgetError(msg) from e
    except (ValueError, RecursionError) as e:
        msg = f"{path.name}: not valid JSON: {e}"
        raise WidgetError(msg) from e

    try:
        return _read(data)
    except WidgetError as e:
        msg = f"{path.name}: {e}"
        raise WidgetError(msg) from e


def _read(data: object) -> tuple[WidgetConfig | None, list[WidgetField]]:
    content = cast("dict[str, object]", data) if type(data) is dict else {}

    if "surfaces" in content:
        return read_config(content), []

    if "data" not in content:
        raise WidgetError(FILE_SHAPES)

    return None, from_payload(content)


def _surface(data: object, where: str, assets: dict[str, str]) -> Surface:
    raw = _map(data, where)
    slots: dict[str, Slot] = {}

    for component, body in _map(raw.get("components"), f"{where}.components").items():
        place = f"{where}.{component}"

        for role, entry in _map(_map(body, place).get("fields"), f"{place}.fields").items():
            slot = _slot(_map(entry, f"{place}.{role}"), assets)

            if slot is not None:
                slots[f"{component}.{role}"] = slot

    return Surface(str(raw.get("layout", "")), slots)


# None for a part that is not filled in yet, as in a draft, or that this version does not know
def _slot(entry: dict[str, object], assets: dict[str, str]) -> Slot | None:
    value = entry.get("value")

    if type(value) is not str or not value.strip():
        return None

    match entry.get("value_type"):
        case Source.DATA:
            kind = _kind(value, entry.get("presentation_type"))
            fallback = entry.get("fallback")
            instead = cast("dict[str, object]", fallback) if type(fallback) is dict else {}
            # A fallback has no fallback of its own
            return Slot(Source.DATA, kind, value, _slot({**instead, "fallback": None}, assets))
        case Source.TEXT:
            return Slot(Source.TEXT, FieldType.TEXT, value)
        case Source.ASSET:
            return Slot(Source.ASSET, FieldType.IMAGE, assets.get(value, value))
        case _:
            return None


# Only text has a choice of presentations, so a field without one is an image
def _kind(name: str, presentation: object) -> FieldType:
    if presentation is None:
        return FieldType.IMAGE

    kind = PRESENTATIONS.get(presentation) if type(presentation) is str else None

    if kind is None:
        fail("widget config", f"{name!r} has an unknown presentation_type", presentation)

    return kind


# Asset names, and IDs in case the config uses those, to their URLs. Discord sends key and
# asset_id, its documentation has name and id
def _assets(resolved: object, application_id: str) -> dict[str, str]:
    found: dict[str, str] = {}

    for entry in cast("list[object]", resolved) if type(resolved) is list else []:
        asset = cast("dict[str, object]", entry) if type(entry) is dict else {}
        key, name = asset.get("asset_id", asset.get("id")), asset.get("key", asset.get("name"))

        if type(key) is str and application_id:
            url = f"{ASSET_CDN}/{application_id}/{key}.png"
            found[key] = url

            if type(name) is str:
                found[name] = url

    return found


def _map(value: object, where: str) -> dict[str, object]:
    if value is None:
        return {}

    if type(value) is not dict:
        fail("widget config", f"{where} is not an object", value)

    return cast("dict[str, object]", value)
