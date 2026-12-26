import json
import re
from datetime import UTC, datetime
from typing import Any

import pytest

from discord_profile_studio.core.exceptions import StorageError
from discord_profile_studio.models import (
    ActivityType,
    Favourite,
    FieldType,
    Presence,
    Profile,
    Slot,
    Source,
    StatusDisplay,
    Surface,
    TimestampMode,
    Timestamps,
    Widget,
    WidgetField,
)
from discord_profile_studio.models.presence import When
from discord_profile_studio.storage.serializers import (
    favourite_from_dict,
    favourite_to_dict,
    presence_from_dict,
    presence_to_dict,
    widget_from_dict,
    widget_to_dict,
)

MOMENT = "2026-01-02T03:04:05+00:00"
PLAIN_JSON_TYPES = {dict, list, str, int, bool, type(None)}


@pytest.fixture
def favourite(favourite: Favourite) -> Favourite:
    level = Slot(Source.DATA, FieldType.NUMBER, "level", fallback=Slot(value="None"))
    favourite.widgets[0].surfaces = {
        "widget_bottom": Surface("widget_bottom_stats", {"stat_1.value": level})
    }
    favourite.profile = Profile("Owl", about="One\nTwo", primary_color="#2F6F5E")
    favourite.presence.when = When("blender", "22:00", "02:00", rotate=True)
    return favourite


def version_1_document() -> dict[str, Any]:
    return {
        "name": "Coding",
        "presence": {
            "client_id": "",
            "name": "Studio",
            "activity_type": 3,
            "status_display": 2,
            "details": "Writing tests",
            "details_url": "https://example.com/details",
            "state": "",
            "state_url": "https://example.com/state",
            "large_image": {"key": "logo", "text": "", "url": "https://example.com/logo.png"},
            "small_image": {"key": "", "text": "", "url": ""},
            "party": {"size": 0, "maximum": 0},
            "timestamps": {"mode": "since_start", "start": None, "end": None},
            "buttons": [{"label": "Repo", "url": "https://example.com"}],
            "when": {"program": "blender", "start": "22:00", "end": "02:00", "rotate": True},
        },
        "widgets": [
            {
                "application_id": "1234567890",
                "name": "Stats",
                "fields": [{"name": "level", "kind": 2, "value": "42", "optional": False}],
                "icon": "",
                "surfaces": {
                    "widget_bottom": {
                        "layout": "widget_bottom_stats",
                        "slots": {
                            "stat_1.value": {
                                "source": "data",
                                "kind": 2,
                                "value": "level",
                                "fallback": {
                                    "source": "custom_string",
                                    "kind": 1,
                                    "value": "None",
                                    "fallback": None,
                                },
                            },
                        },
                    },
                },
            },
        ],
        "profile": {"display_name": "Owl", "about": "One\nTwo", "primary_color": "#2F6F5E"},
        "tags": ["dev"],
        "created_at": MOMENT,
        "updated_at": MOMENT,
    }


def steps(path: str) -> list[str | int]:
    return [int(index) if index else key for key, index in re.findall(r"(\w+)|\[(\d+)\]", path)]


def replace_at(document: dict[str, Any], path: str, value: object) -> None:
    *parents, last = steps(path)
    target: Any = document
    for step in parents:
        target = target[step]
    target[last] = value


def json_types(value: object) -> set[type]:
    found: set[type] = {type(value)}
    if isinstance(value, dict):
        for item in value.values():  # pyright: ignore[reportUnknownVariableType]
            found |= json_types(item)
    if isinstance(value, list):
        for item in value:  # pyright: ignore[reportUnknownVariableType]
            found |= json_types(item)
    return found


def test_favourite_to_dict_writes_the_version_1_format(favourite: Favourite):
    assert favourite_to_dict(favourite) == version_1_document()


def test_favourite_to_dict_holds_only_plain_json_types(favourite: Favourite):
    assert json_types(favourite_to_dict(favourite)) <= PLAIN_JSON_TYPES


def test_favourite_survives_a_round_trip_through_json_text(favourite: Favourite):
    text = json.dumps(favourite_to_dict(favourite))

    assert favourite_from_dict(json.loads(text)) == favourite


def test_round_trip_rebuilds_enum_members_not_raw_values(favourite: Favourite):
    loaded = favourite_from_dict(json.loads(json.dumps(favourite_to_dict(favourite))))

    assert type(loaded.presence.activity_type) is ActivityType
    assert type(loaded.presence.status_display) is StatusDisplay
    assert type(loaded.presence.timestamps.mode) is TimestampMode
    assert type(loaded.widgets[0].fields[0].kind) is FieldType
    slot = loaded.widgets[0].surfaces["widget_bottom"].slots["stat_1.value"]
    assert (type(slot.source), type(slot.kind), type(slot.fallback)) == (Source, FieldType, Slot)


# Written before widgets kept their layout
def test_a_widget_without_a_layout_is_read_with_an_empty_one():
    old = {
        "application_id": "1",
        "name": "Art",
        "fields": [{"name": "a", "kind": 1, "value": "x"}],
    }

    assert widget_from_dict(old) == Widget("1", "Art", [WidgetField("a", FieldType.TEXT, "x")])


@pytest.mark.parametrize(
    ("surfaces", "where"),
    [
        ([], r"widget\.surfaces: expected dict"),
        ({"widget_top": []}, r"widget\.surfaces\.widget_top: expected an object"),
        ({"widget_top": {"slots": {"a.b": 5}}}, r"slots\.a\.b: expected an object"),
        ({"widget_top": {"slots": {"a.b": {"source": "x"}}}}, "unknown Source value"),
        ({"widget_top": {"slots": {"a.b": {"fallback": "x"}}}}, r"a\.b\.fallback: expected"),
    ],
)
def test_a_broken_layout_says_where(surfaces: object, where: str):
    with pytest.raises(StorageError, match=where):
        widget_from_dict({"application_id": "1", "surfaces": surfaces})


@pytest.mark.parametrize("mode", list(TimestampMode), ids=lambda mode: mode.name)
def test_every_timestamp_mode_is_read_back_as_the_same_member(mode: TimestampMode):
    written = json.loads(json.dumps(presence_to_dict(Presence(timestamps=Timestamps(mode=mode)))))

    assert presence_from_dict(written).timestamps.mode is mode


def test_presence_and_widget_survive_their_own_round_trip(favourite: Favourite):
    widget = Widget(
        "1", "Art", [WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png")]
    )

    assert presence_from_dict(presence_to_dict(favourite.presence)) == favourite.presence
    assert widget_from_dict(widget_to_dict(widget)) == widget


def test_favourite_with_only_required_keys_gets_model_defaults():
    loaded = favourite_from_dict({"name": "Bare", "created_at": MOMENT, "updated_at": MOMENT})

    moment = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert loaded == Favourite(name="Bare", created_at=moment, updated_at=moment)


def test_nested_objects_with_no_keys_get_model_defaults():
    assert presence_from_dict({"timestamps": {}, "party": {}}) == Presence()
    assert widget_from_dict({}) == Widget()


def test_timestamps_start_and_end_accept_null_and_integers():
    loaded = presence_from_dict({"timestamps": {"start": 10, "end": None}})

    assert loaded.timestamps == Timestamps(start=10, end=None)


@pytest.mark.parametrize("key", ["name", "created_at", "updated_at"])
def test_missing_required_key_raises_with_its_path(key: str):
    document = version_1_document()
    del document[key]

    with pytest.raises(StorageError, match=re.escape(f"favourite.{key}: required key")):
        favourite_from_dict(document)


@pytest.mark.parametrize("name", ["", " ", "\t\n", "\u00a0"])
def test_blank_name_raises_with_its_path(name: str):
    document = version_1_document()
    document["name"] = name

    with pytest.raises(StorageError, match=re.escape("favourite.name: name is blank")):
        favourite_from_dict(document)


@pytest.mark.parametrize(
    "path",
    [
        "detials",
        "presence.detials",
        "presence.timestamps.begin",
        "presence.buttons[0].href",
        "widgets[0].colour",
    ],
)
def test_unknown_key_raises_with_its_path(path: str):
    document = version_1_document()
    replace_at(document, path, "x")

    with pytest.raises(StorageError, match=re.escape(f"favourite.{path}: unknown key")):
        favourite_from_dict(document)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        pytest.param("name", 1, id="int-for-str"),
        pytest.param("presence.party.size", True, id="bool-for-int"),
        pytest.param("presence.party.maximum", 2.0, id="float-for-int"),
        pytest.param("presence.timestamps.start", "1", id="str-for-optional-int"),
        pytest.param("presence.activity_type", "3", id="str-for-int-enum"),
        pytest.param("presence.activity_type", 3.0, id="float-for-int-enum"),
        pytest.param("presence.status_display", "2", id="str-for-status-display"),
        pytest.param("presence.large_image.url", None, id="null-for-asset-url"),
        pytest.param("presence", [], id="list-for-object"),
        pytest.param("presence.buttons", {}, id="object-for-list"),
        pytest.param("presence.buttons[0]", "Repo", id="str-for-button"),
        pytest.param("widgets[0].fields", {}, id="object-for-fields"),
        pytest.param("widgets[0].fields[0].kind", "2", id="str-for-field-kind"),
        pytest.param("widgets[0].fields[0].value", 42, id="int-for-field-value"),
        pytest.param("tags[0]", 7, id="int-tag"),
        pytest.param("created_at", 1767323045, id="int-for-timestamp"),
    ],
)
def test_wrong_type_raises_with_its_path(path: str, value: object):
    document = version_1_document()
    replace_at(document, path, value)

    with pytest.raises(StorageError, match=re.escape(f"favourite.{path}")) as caught:
        favourite_from_dict(document)

    assert "expected" in str(caught.value)


def test_favourite_that_is_not_an_object_raises():
    with pytest.raises(StorageError, match=re.escape("favourite: expected an object")):
        favourite_from_dict(["Coding"])


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("presence.activity_type", 1),
        ("presence.status_display", 3),
        ("presence.timestamps.mode", "later"),
        ("widgets[0].fields[0].kind", 5),
    ],
)
def test_unknown_enum_value_raises_and_chains_the_lookup_error(path: str, value: object):
    document = version_1_document()
    replace_at(document, path, value)

    with pytest.raises(StorageError, match=re.escape(f"favourite.{path}: unknown")) as caught:
        favourite_from_dict(document)

    assert type(caught.value.__cause__) is ValueError


def test_naive_timestamp_raises():
    document = version_1_document()
    replace_at(document, "updated_at", "2026-01-02T03:04:05")

    with pytest.raises(StorageError, match=re.escape("updated_at: timestamp has no time zone")):
        favourite_from_dict(document)


def test_malformed_timestamp_raises_and_chains_the_parse_error():
    document = version_1_document()
    replace_at(document, "created_at", "yesterday")

    with pytest.raises(StorageError, match=re.escape("created_at: invalid ISO 8601")) as caught:
        favourite_from_dict(document)

    assert type(caught.value.__cause__) is ValueError


def test_timestamp_offset_is_kept_as_the_same_instant():
    document = version_1_document()
    replace_at(document, "created_at", "2026-01-02T05:04:05+02:00")

    loaded = favourite_from_dict(document)

    assert loaded.created_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def test_error_message_shows_the_bad_value():
    document = version_1_document()
    replace_at(document, "presence.party.size", "four")

    with pytest.raises(StorageError, match=re.escape("got 'four'")):
        favourite_from_dict(document)


def test_error_path_starts_with_the_given_location():
    document = version_1_document()
    del document["name"]

    with pytest.raises(StorageError, match=re.escape("favourites[2].name")):
        favourite_from_dict(document, where="favourites[2]")
