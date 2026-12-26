import pytest

from discord_profile_studio.models import FieldType, Slot, Source, WidgetField
from discord_profile_studio.widgets.display import (
    Content,
    content,
    shown,
    shown_duration,
    shown_number,
)

TEXT, NUMBER, IMAGE = FieldType.TEXT, FieldType.NUMBER, FieldType.IMAGE
DURATION = FieldType.DURATION


# What Intl.NumberFormat("en", {notation: "compact"}) prints in V8, the engine of Discord's client
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, "0"),
        (-0.0, "0"),
        (7, "7"),
        (999.4, "999"),
        (999.5, "1K"),
        (1049, "1K"),
        (1050, "1.1K"),
        (1500, "1.5K"),
        (1950, "2K"),
        (9949, "9.9K"),
        (9950, "10K"),
        (12345, "12K"),
        (99500, "100K"),
        (999499, "999K"),
        (999500, "1M"),
        (1250000, "1.3M"),
        (999999999, "1B"),
        (1.5e12, "1.5T"),
        (1e15, "1000T"),
        (1234567890123456, "1235T"),
        (1e16, "10,000T"),
        (1e21, "1,000,000,000T"),
        (0.05, "0.05"),
        (0.0512, "0.051"),
        (0.125, "0.13"),
        (1.005, "1"),
        (1.25, "1.3"),
        (9.96, "10"),
        (12.5, "13"),
        (69.41, "69"),
        (-1500, "-1.5K"),
        (-999999, "-1M"),
        (1e-7, "0.0000001"),
        (2**53 + 1, "9007T"),
    ],
)
def test_a_number_is_compact_like_discords(value: float, expected: str):
    assert shown_number(value) == expected


@pytest.mark.parametrize("value", [1.7976931348623157e308, -1.7e308, 5e-324])
def test_the_ends_of_the_number_range_do_not_break_the_preview(value: float):
    assert shown_number(value)


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        (0, "0s"),
        (999, "0s"),
        (59_999, "59s"),
        (60_000, "1m"),
        (61_000, "1m 1s"),
        (3_600_000, "1h"),
        (3_661_000, "1h 1m"),
        (23_400_000, "6h 30m"),
        (360_000_000, "100h"),
    ],
)
def test_a_duration_is_written_in_its_two_largest_units(length: float, expected: str):
    assert shown_duration(length) == expected


def test_a_value_that_is_not_right_yet_shows_as_typed():
    assert shown(WidgetField("a", NUMBER, " lots ")) == "lots"
    assert shown(WidgetField("a", DURATION, "a while")) == "a while"
    assert shown(WidgetField("a", DURATION, "90m")) == "1h 30m"


FALLBACK = Slot(Source.TEXT, TEXT, "Unranked")


@pytest.mark.parametrize(
    ("slot", "value", "expected"),
    [
        pytest.param(FALLBACK, "", Content(text="Unranked"), id="fixed-text"),
        pytest.param(Slot(Source.ASSET, IMAGE, "logo"), "", Content(image="logo"), id="asset"),
        pytest.param(Slot(Source.DATA, TEXT, "key"), " Gold ", Content(text="Gold"), id="text"),
        pytest.param(Slot(Source.DATA, NUMBER, "key"), "1500", Content(text="1.5K"), id="number"),
        pytest.param(Slot(Source.DATA, DURATION, "key"), "90m", Content(text="1h 30m"), id="time"),
        pytest.param(
            Slot(Source.DATA, IMAGE, "key"),
            " https://example.com/a.png ",
            Content(image="https://example.com/a.png"),
            id="image",
        ),
        pytest.param(Slot(Source.DATA, TEXT, "key"), " ", Content(issue="No value yet"), id="none"),
        pytest.param(
            Slot(Source.DATA, NUMBER, "key"), "x", Content(issue="Expected a number"), id="wrong"
        ),
        pytest.param(
            Slot(Source.DATA, TEXT, "key", FALLBACK), " ", Content(text="Unranked"), id="fallback"
        ),
        pytest.param(
            Slot(Source.DATA, TEXT, "key", FALLBACK), "Gold", Content(text="Gold"), id="no-need"
        ),
        # A wrong value is sent to nobody, so its fallback is no comfort
        pytest.param(
            Slot(Source.DATA, NUMBER, "key", FALLBACK),
            "x",
            Content(issue="Expected a number"),
            id="wrong-with-fallback",
        ),
    ],
)
def test_content_of_one_place(slot: Slot, value: str, expected: Content):
    assert content(slot, {"key": WidgetField("key", slot.kind, value)}) == expected


def test_a_place_whose_field_is_gone_says_so_instead_of_failing():
    assert content(Slot(Source.DATA, TEXT, "key"), {}) == Content(issue="No value yet")
