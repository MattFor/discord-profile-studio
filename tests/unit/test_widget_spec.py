import json
import re
from typing import Any

import pytest

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models import FieldType, Slot, Source, Surface, WidgetField
from discord_profile_studio.widgets.spec import (
    PRIMARY,
    Spec,
    fit,
    from_payload,
    image_url,
    milliseconds,
    problem,
    problems,
    spec,
    to_payload,
)

TEXT, NUMBER, IMAGE = FieldType.TEXT, FieldType.NUMBER, FieldType.IMAGE
DURATION = FieldType.DURATION


def sample(*entries: object) -> dict[str, Any]:
    return {"data": {"dynamic": list(entries)}}


def wanted(*fields: WidgetField) -> Spec:
    return {field.name: field for field in fields}


def surface(**slots: Slot) -> Surface:
    return Surface("widget_bottom_stats", slots)


def shows(name: str, kind: FieldType, *, fallback: bool = False) -> Slot:
    return Slot(Source.DATA, kind, name, Slot(Source.TEXT, TEXT, "None") if fallback else None)


WANTED = wanted(
    WidgetField("rank", TEXT), WidgetField("level", NUMBER), WidgetField("cover", IMAGE)
)


def test_spec_collects_user_data_and_skips_the_fixed_parts():
    layouts = {
        "widget_top": surface(a=shows("rank", TEXT), b=Slot(Source.TEXT, TEXT, "Season 3")),
        "mini_profile": surface(c=shows("level", NUMBER), d=Slot(Source.ASSET, IMAGE, "logo")),
    }

    assert spec(layouts) == wanted(WidgetField("rank", TEXT), WidgetField("level", NUMBER))
    assert spec({}) == {}


def test_spec_refuses_a_key_shown_as_two_types():
    layouts = {"widget_top": surface(a=shows("rank", TEXT), b=shows("rank", IMAGE))}

    with pytest.raises(WidgetError, match="'rank' is shown as both text and an image"):
        spec(layouts)


def test_a_key_can_be_a_number_in_one_place_and_a_duration_in_another():
    layouts = {"widget_top": surface(a=shows("played", DURATION), b=shows("played", NUMBER))}

    assert spec(layouts) == wanted(WidgetField("played", DURATION))


@pytest.mark.parametrize(
    ("first", "second", "optional"),
    [(True, True, True), (True, False, False), (False, True, False), (False, False, False)],
)
def test_a_field_is_optional_only_when_every_place_has_a_fallback(
    *, first: bool, second: bool, optional: bool
):
    layouts = {
        "widget_top": surface(a=shows("rank", TEXT, fallback=first)),
        "mini_profile": surface(a=shows("rank", TEXT, fallback=second)),
    }

    assert spec(layouts)["rank"].optional is optional


def test_fit_keeps_values_that_still_match_and_adds_the_rest():
    fields = [
        WidgetField("rank", TEXT, "Gold"),
        WidgetField("level", TEXT, "7"),
        WidgetField("gone", TEXT, "x"),
    ]

    assert fit(fields, WANTED) == [
        WidgetField("rank", TEXT, "Gold"),
        WidgetField("level", NUMBER, ""),
        WidgetField("cover", IMAGE, ""),
    ]


def test_fit_lets_a_later_value_win():
    fields = [WidgetField("rank", TEXT, "stored"), WidgetField("rank", TEXT, "sample")]

    assert fit(fields, wanted(WidgetField("rank", TEXT))) == [WidgetField("rank", TEXT, "sample")]


def test_fit_ignores_a_later_value_of_the_wrong_kind():
    fields = [WidgetField("level", NUMBER, "7"), WidgetField("level", TEXT, "seven")]

    assert fit(fields, wanted(WidgetField("level", NUMBER))) == [WidgetField("level", NUMBER, "7")]


# Sample data and stored profiles hold a duration as a plain number
def test_fit_takes_a_number_for_a_duration_and_what_the_layout_says_about_it():
    layout_field = WidgetField("played", DURATION, optional=True)

    assert fit([WidgetField("played", NUMBER, "23400000")], wanted(layout_field)) == [
        WidgetField("played", DURATION, "23400000", optional=True)
    ]


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        (WidgetField("a", TEXT, "Gold"), None),
        (WidgetField("a", TEXT, " "), "no value yet"),
        (WidgetField("a", TEXT, " ", optional=True), None),
        (WidgetField("a", TEXT, "x" * 100), None),
        (WidgetField("a", TEXT, "x" * 101), "longer than 100 characters"),
        (WidgetField("a", NUMBER, "1e3"), None),
        (WidgetField("a", NUMBER, "12²"), "expected a number"),
        (WidgetField("a", NUMBER, "inf"), "expected a number"),
        (WidgetField("a", NUMBER, "9" * 400), "expected a number"),
        (WidgetField("a", NUMBER, "lots", optional=True), "expected a number"),
        (WidgetField("total_wins", NUMBER, "57"), None),
        (WidgetField("total_wins", NUMBER, "57.5"), "expected a whole number"),
        (WidgetField("total_wins", NUMBER, "many"), "expected a whole number"),
        (WidgetField("playtime_hours", NUMBER, "69.41"), None),
        (WidgetField("a", DURATION, "6h 30m"), None),
        (WidgetField("a", DURATION, "a while"), "expected a duration like 6h 30m"),
        (WidgetField("a", IMAGE, "http://127.0.0.1:8765/a.png"), None),
        (WidgetField("a", IMAGE, "cdn.example.com/a.png"), "expected an image URL"),
    ],
)
def test_problem_checks_one_value(field: WidgetField, expected: str | None):
    assert problem(field) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("6h 30m", 23_400_000),
        ("6H30M", 23_400_000),
        ("1d", 86_400_000),
        ("1d 2h 3m 4s", 93_784_000),
        (" 90 s ", 90_000),
        ("1.5h", 5_400_000),
        ("0s", 0),
        ("23400000", 23_400_000),
        ("0", 0),
        ("-5", None),
        ("30m 6h", None),
        ("6 hours", None),
        ("h", None),
        ("", None),
        ("9999999999h", None),
        ("\uff16h", None),
    ],
)
def test_milliseconds_reads_a_duration_or_a_plain_number(text: str, expected: float | None):
    assert milliseconds(text) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://example.com/a.png", True),
        ("https://", False),
        ("https:///a.png", False),
        ("https://[", False),
        ("data:image/png;base64,AAAA", False),
    ],
)
def test_image_url_needs_a_web_scheme_and_a_host(value: str, *, expected: bool):
    assert image_url(value) is expected


def test_problems_is_empty_when_every_field_fits():
    fields = [
        WidgetField("rank", TEXT, "Gold"),
        WidgetField("level", NUMBER, "42"),
        WidgetField("cover", IMAGE, "https://example.com/a.png"),
        WidgetField("unused", TEXT, ""),
    ]

    assert problems(fields, WANTED) == []


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        pytest.param(None, "level: missing, the widget shows a number here", id="missing"),
        pytest.param(WidgetField("level", TEXT, "x"), "this is text", id="wrong-kind"),
        pytest.param(WidgetField("level", NUMBER, "  "), "level: no value yet", id="blank"),
        pytest.param(WidgetField("level", NUMBER, "lots"), "expected a number", id="not-a-number"),
        pytest.param(WidgetField("level", NUMBER, "nan"), "expected a number", id="nan"),
    ],
)
def test_problems_names_what_is_wrong_with_a_number(field: WidgetField | None, expected: str):
    found = problems([field] if field else [], wanted(WidgetField("level", NUMBER)))

    assert len(found) == 1
    assert expected in found[0]


def test_problems_wants_a_web_url_for_an_image():
    found = problems(
        [WidgetField("cover", IMAGE, "ftp://example.com/a.png")],
        wanted(WidgetField("cover", IMAGE)),
    )

    assert found == ["cover: expected an image URL, got 'ftp://example.com/a.png'"]


def test_problems_lets_an_optional_field_be_missing_or_empty():
    layout_field = WidgetField("rank", TEXT, optional=True)

    assert problems([], wanted(layout_field)) == []
    assert problems([WidgetField("rank", TEXT, "")], wanted(layout_field)) == []


# The layout decides, a favourite saved before its fallback went away still says optional
def test_problems_takes_the_type_and_the_fallback_from_the_layout():
    stale = [WidgetField("rank", TEXT, "", optional=True), WidgetField("played", NUMBER, "6h")]
    layouts = wanted(WidgetField("rank", TEXT), WidgetField("played", DURATION))

    assert problems(stale, layouts) == ["rank: no value yet"]


def test_problems_counts_the_custom_values_that_discord_takes():
    fields = [WidgetField(f"stat {i}", NUMBER, "1") for i in range(31)]
    own = [WidgetField("total_wins", NUMBER, "1")]

    assert problems([*fields[:30], *own], wanted(*fields[:30], *own)) == []
    assert problems(fields, wanted(*fields)) == ["31 custom values, Discord takes at most 30"]


def test_problems_names_a_field_whose_name_is_too_long_for_discord():
    longest, longer = (WidgetField("n" * length, TEXT, "x") for length in (100, 101))

    assert problems([longest], wanted(longest)) == []
    assert problems([longer], wanted(longer)) == [
        f"{'n' * 20}...: the name is longer than 100 characters"
    ]


def test_problems_measures_the_values_together():
    fields = [
        WidgetField(f"picture {i}", IMAGE, f"https://example.com/{'a' * 1000}") for i in range(11)
    ]

    assert problems(fields[:9], wanted(*fields[:9])) == []
    assert problems(fields, wanted(*fields)) == [
        "the values are larger than 10 KB together, shorten the URLs"
    ]


def test_to_payload_puts_discords_own_stats_in_primary():
    fields = [
        WidgetField("rank_name", TEXT, "Silver"),
        WidgetField("rank_image", IMAGE, "https://example.com/silver.png"),
        WidgetField("total_wins", NUMBER, "57"),
        WidgetField("playtime_hours", NUMBER, "69.41"),
        WidgetField("Dungeons Cleared", NUMBER, "3"),
        # Of another type than Discord's stat, so it can only be a custom one
        WidgetField("season", NUMBER, "3"),
    ]

    assert to_payload(fields) == {
        "data": {
            "primary": {
                "rank_name": "Silver",
                "rank_image": {"url": "https://example.com/silver.png"},
                "total_wins": 57,
                "playtime_hours": 69.41,
            },
            "dynamic": [
                {"name": "Dungeons Cleared", "type": 2, "value": 3},
                {"name": "season", "type": 2, "value": 3},
            ],
        }
    }


# The names in Discord's Application Identity Profile reference
def test_primary_has_every_stat_that_discord_documents():
    kinds = {kind: {name for name, k in PRIMARY.items() if k is kind} for kind in FieldType}

    assert kinds[TEXT] == {"season", "rank_name", "highest_rank", "featured_played_character"}
    assert kinds[IMAGE] == {
        "rank_image",
        "highest_rank_image",
        "featured_played_character_image",
    }
    assert len(kinds[NUMBER]) == 11
    assert {"playtime_hours", "total_deaths", "current_period_assists"} <= kinds[NUMBER]


def test_to_payload_sends_a_duration_in_milliseconds_and_leaves_an_empty_optional_out():
    fields = [
        WidgetField("played", DURATION, "6h 30m"),
        WidgetField("rank", TEXT, " ", optional=True),
        WidgetField("note", TEXT, "x", optional=True),
    ]

    assert to_payload(fields) == sample(
        {"name": "played", "type": 2, "value": 23_400_000},
        {"name": "note", "type": 1, "value": "x"},
    )


def test_to_payload_refuses_a_duration_that_is_not_one():
    with pytest.raises(WidgetError, match="played: expected a duration"):
        to_payload([WidgetField("played", DURATION, "soon")])


def test_from_payload_reads_primary_and_dynamic_and_skips_unknown_stats():
    profile = {
        "username": "player",
        "data": {
            "primary": {"rank_name": "Silver", "total_wins": 57, "from_the_future": 1},
            "dynamic": [{"name": "note", "type": 1, "value": "x"}],
        },
    }

    assert from_payload(profile) == [
        WidgetField("rank_name", TEXT, "Silver"),
        WidgetField("total_wins", NUMBER, "57"),
        WidgetField("note", TEXT, "x"),
    ]


def test_to_payload_writes_discord_type_codes_and_value_shapes():
    fields = [
        WidgetField("rank", TEXT, "Gold"),
        WidgetField("level", NUMBER, "42"),
        WidgetField("ratio", NUMBER, "0.5"),
        WidgetField("cover", IMAGE, " https://example.com/a.png "),
    ]

    assert to_payload(fields) == sample(
        {"name": "rank", "type": 1, "value": "Gold"},
        {"name": "level", "type": 2, "value": 42},
        {"name": "ratio", "type": 2, "value": 0.5},
        {"name": "cover", "type": 3, "value": {"url": "https://example.com/a.png"}},
    )


def test_to_payload_refuses_a_number_that_is_not_one():
    with pytest.raises(WidgetError, match="level: expected a number"):
        to_payload([WidgetField("level", NUMBER, "lots")])


def test_payload_survives_a_round_trip_through_json():
    fields = [
        WidgetField("total_wins", NUMBER, "57"),
        WidgetField("rank", TEXT, "Gold"),
        WidgetField("level", NUMBER, "42"),
        WidgetField("ratio", NUMBER, "0.5"),
        WidgetField("cover", IMAGE, "https://example.com/a.png"),
    ]

    assert from_payload(json.loads(json.dumps(to_payload(fields)))) == fields


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        pytest.param({}, '{"data": {"dynamic": [...]}}', id="no-data"),
        pytest.param({"data": {"dynamic": {}}}, '{"data": {"dynamic"', id="object-for-dynamic"),
        pytest.param({"data": {}}, '{"data": {"dynamic": [...]}}', id="empty-data"),
        pytest.param({"data": {"primary": []}}, '{"data": {"dynamic"', id="list-for-primary"),
        pytest.param(
            {"data": {"primary": {"total_wins": "57"}}}, "data.primary.total_wins", id="str-stat"
        ),
        pytest.param(sample("rank"), "data.dynamic[0]: expected an object", id="str-entry"),
        pytest.param(sample({"name": " ", "type": 1, "value": "x"}), "[0].name", id="blank-name"),
        pytest.param(sample({"name": "a", "type": 4, "value": "x"}), "[0].type", id="type-4"),
        pytest.param(sample({"name": "a", "type": True, "value": "x"}), "[0].type", id="bool-type"),
        pytest.param(sample({"name": "a", "type": 1, "value": 5}), "a string", id="int-text"),
        pytest.param(sample({"name": "a", "type": 2, "value": True}), "a number", id="bool-num"),
        pytest.param(sample({"name": "a", "type": 2, "value": "5"}), "a number", id="str-num"),
        pytest.param(
            sample({"name": "a", "type": 3, "value": "https://x"}), '{"url"', id="str-img"
        ),
    ],
)
def test_from_payload_refuses_malformed_sample_data(payload: object, message: str):
    with pytest.raises(WidgetError, match=re.escape(message)):
        from_payload(payload)
