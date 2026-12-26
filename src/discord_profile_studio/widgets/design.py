import re
import unicodedata

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models.widget import FieldType, Slot, Source, Surface

MAX_STATS = 6
LABEL_LIMIT = 256
STAT_KINDS = (FieldType.TEXT, FieldType.NUMBER, FieldType.DURATION)

# What a statistic is called on the widget, and the type of its value
type Stat = tuple[str, FieldType]


# A layout for all five places of a widget, with a progress bar when it has no statistics.
# Everything but the labels is a field, so it can change later without a new layout
def design(stats: list[Stat]) -> dict[str, Surface]:
    if len(stats) > MAX_STATS:
        msg = f"a widget has room for {MAX_STATS} statistics, got {len(stats)}"
        raise WidgetError(msg)

    picture = _data(FieldType.IMAGE, "picture")
    subtitle = _data(FieldType.TEXT, "subtitle")
    top = {
        "title.text": _data(FieldType.TEXT, "title"),
        "subtitle_1.text": subtitle,
        "hero_image.image": picture,
    }
    small = {"stat.text": subtitle, "stat.icon": picture}

    return {
        "widget_top": Surface("widget_top_hero", top),
        "widget_bottom": _statistics(stats) if stats else _progress(picture),
        "add_widget_preview": Surface("add_widget_preview_hero", {"hero_image.image": picture}),
        "mini_profile": Surface("mini_profile_hero_stat", {**small, "hero_image.image": picture}),
        "activity_accessory": Surface("activity_accessory_stat", small),
    }


# The statistics that a layout shows, as far as design can make them
def statistics(surfaces: dict[str, Surface]) -> list[Stat]:
    slots = surfaces.get("widget_bottom", Surface()).slots
    found: list[Stat] = []

    for position in range(1, MAX_STATS + 1):
        label, value = slots.get(f"stat_{position}.label"), slots.get(f"stat_{position}.value")

        if label and value and label.source is Source.TEXT and value.kind in STAT_KINDS:
            found.append((label.value, value.kind))

    return found


def _statistics(stats: list[Stat]) -> Surface:
    slots: dict[str, Slot] = {}
    names: set[str] = set()

    for position, (label, kind) in enumerate(stats, start=1):
        if not label.strip() or len(label) > LABEL_LIMIT:
            msg = f"statistic {position} needs a label of 1 to {LABEL_LIMIT} characters"
            raise WidgetError(msg)

        name = _name(label, position)

        if name in names:
            msg = f"two statistics are called {label.strip()!r}"
            raise WidgetError(msg)

        names.add(name)
        slots[f"stat_{position}.value"] = _data(kind, name)
        slots[f"stat_{position}.label"] = Slot(Source.TEXT, FieldType.TEXT, label.strip())

    return Surface("widget_bottom_stats", slots)


def _progress(picture: Slot) -> Surface:
    slots = {
        "objective.name": _data(FieldType.TEXT, "goal"),
        "objective.description": _data(FieldType.TEXT, "goal_details"),
        "objective.image": picture,
        "progress.current": _data(FieldType.NUMBER, "progress"),
        "progress.max": _data(FieldType.NUMBER, "progress_max"),
    }

    return Surface("widget_bottom_progress", slots)


# The prefix keeps it apart from the other fields and from the names that Discord reserves
def _name(label: str, position: int) -> str:
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")

    return f"stat_{words[:40].rstrip('_') or position}"


def _data(kind: FieldType, name: str) -> Slot:
    return Slot(Source.DATA, kind, name)
