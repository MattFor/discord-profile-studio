from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal, localcontext

from discord_profile_studio.models.widget import FieldType, Slot, Source, WidgetField
from discord_profile_studio.widgets.spec import milliseconds, number, problem

SUFFIXES = {3: "K", 6: "M", 9: "B", 12: "T"}
THOUSAND = 1000
# The compact form has separators from five digits on, 1000T but 10,000T
GROUPED = 10 * THOUSAND
# Enough digits for the largest number a JavaScript client can hold
PRECISION = 330


# What one place of the widget shows: a text, an image, or what is wrong with its value
@dataclass(slots=True, frozen=True)
class Content:
    text: str = ""
    # A URL, or the key of one of the application's assets
    image: str = ""
    issue: str = ""


# Exact numbers are for a progress bar, where Discord writes 1157/100 and not 1.2K/100
def content(slot: Slot, fields: Mapping[str, WidgetField], *, exact: bool = False) -> Content:
    if slot.source is Source.TEXT:
        return Content(text=slot.value)

    if slot.source is Source.ASSET:
        return Content(image=slot.value)

    # A field can be shown as a number in one place and as a duration in another
    field = replace(fields.get(slot.value, WidgetField(slot.value)), kind=slot.kind)

    if slot.fallback is not None and not field.value.strip():
        return content(slot.fallback, fields, exact=exact)

    issue = problem(replace(field, optional=False))

    if issue is not None:
        return Content(issue=issue[:1].upper() + issue[1:])

    if slot.kind is FieldType.IMAGE:
        return Content(image=field.value.strip())

    return Content(text=shown(field, exact=exact))


# A value as Discord writes it; one that is not right yet stays as typed
def shown(field: WidgetField, *, exact: bool = False) -> str:
    text = field.value.strip()

    if field.kind is FieldType.NUMBER and (value := number(text)) is not None:
        return f"{Decimal(repr(float(value))).normalize():f}" if exact else shown_number(value)

    if field.kind is FieldType.DURATION and (length := milliseconds(text)) is not None:
        return shown_duration(length)

    return text


# Compact like Discord's client, 1500 is 1.5K: two digits below 10, whole numbers above
def shown_number(value: float) -> str:
    # A double, as the client reads it
    exact = Decimal(repr(float(value)))

    with localcontext(prec=PRECISION):
        amount, suffix = _rounded(exact), ""

        for power, letter in SUFFIXES.items():
            if abs(amount) < THOUSAND:
                break

            amount, suffix = _rounded(exact.scaleb(-power)), letter

        grouped = "," if abs(amount) >= GROUPED else ""

        return f"{amount.normalize() if amount else Decimal(0):{grouped}f}{suffix}"


def _rounded(value: Decimal) -> Decimal:
    if not value:
        return value

    places = min(0, value.adjusted() - 1)

    return value.quantize(Decimal(1).scaleb(places), ROUND_HALF_UP)


# Discord documents 23400000 as 6h 30m, shorter ones follow the same pattern
def shown_duration(length: float) -> str:
    minutes, seconds = divmod(int(length // 1000), 60)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{hours}h", f"{minutes}m"] if hours else [f"{minutes}m", f"{seconds}s"]

    return " ".join(part for part in parts if part[:-1] != "0") or "0s"
