from dataclasses import dataclass, field
from enum import IntEnum, StrEnum


class FieldType(IntEnum):
    # Discord's wire codes for a dynamic value's "type"
    TEXT = 1
    NUMBER = 2
    IMAGE = 3
    # Not a wire code: Discord takes the milliseconds as a number and shows 6h 30m
    DURATION = 4

    @property
    def wire(self) -> "FieldType":
        return FieldType.NUMBER if self is FieldType.DURATION else self


# Where a slot of the widget takes its content from, by Discord's names
class Source(StrEnum):
    DATA = "data"
    TEXT = "custom_string"
    ASSET = "application_asset"


@dataclass(slots=True)
class WidgetField:
    name: str = ""
    kind: FieldType = FieldType.TEXT
    # Text, a number or duration written out, or an image URL
    value: str = ""
    # The widget has a fallback for it, so it may stay empty
    optional: bool = False


# One place of the widget that shows something
@dataclass(slots=True)
class Slot:
    source: Source = Source.TEXT
    kind: FieldType = FieldType.TEXT
    # The name of a field, the text itself, or an image as its URL or asset key
    value: str = ""
    # Shown while the field has no value
    fallback: "Slot | None" = None


# One part of the widget, like its top half
@dataclass(slots=True)
class Surface:
    layout: str = ""
    # By component and role, like "stat_1.label"
    slots: dict[str, Slot] = field(default_factory=dict)


# One Developer Portal application. Its layout is designed on Discord, surfaces is a copy for the
# preview; only the values belong to the favourite.
@dataclass(slots=True)
class Widget:
    application_id: str = ""
    name: str = ""
    fields: list[WidgetField] = field(default_factory=list)
    # URL of the application's icon
    icon: str = ""
    surfaces: dict[str, Surface] = field(default_factory=dict)
