from datetime import datetime
from typing import Any

import pytest

from discord_profile_studio.models import (
    Asset,
    Button,
    Favourite,
    Party,
    Presence,
    StatusDisplay,
    TimestampMode,
    Timestamps,
)
from discord_profile_studio.rpc.payload import to_payload

MOMENTS = {"started": 100, "connected": 200, "updated": 300, "now": 1_800_000_000}


def payload(presence: Presence) -> dict[str, Any]:
    return to_payload(presence, **MOMENTS)


def test_maps_every_filled_field(favourite: Favourite):
    assert payload(favourite.presence) == {
        "type": 3,
        "name": "Studio",
        "status_display_type": 2,
        "details": "Writing tests",
        "details_url": "https://example.com/details",
        "state_url": "https://example.com/state",
        "timestamps": {"start": 100},
        "assets": {"large_image": "logo", "large_url": "https://example.com/logo.png"},
        "buttons": [{"label": "Repo", "url": "https://example.com"}],
    }


def test_an_empty_presence_sends_only_the_activity_type():
    assert payload(Presence()) == {"type": 0}


@pytest.mark.parametrize(
    ("mode", "start"),
    [
        (TimestampMode.SINCE_START, 100),
        (TimestampMode.SINCE_CONNECT, 200),
        (TimestampMode.SINCE_UPDATE, 300),
    ],
)
def test_relative_modes_start_at_their_moment(mode: TimestampMode, start: int):
    presence = Presence(timestamps=Timestamps(mode=mode))

    assert payload(presence)["timestamps"] == {"start": start}


def test_local_time_starts_at_local_midnight():
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.LOCAL_TIME))
    start: int = payload(presence)["timestamps"]["start"]

    moment = datetime.fromtimestamp(start).astimezone()
    now = datetime.fromtimestamp(MOMENTS["now"]).astimezone()
    assert (moment.date(), moment.hour, moment.minute, moment.second) == (now.date(), 0, 0, 0)


def test_custom_mode_sends_only_the_ends_that_are_set():
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.CUSTOM, end=500))

    assert payload(presence)["timestamps"] == {"end": 500}


@pytest.mark.parametrize("start", [500, MOMENTS["now"]])
def test_a_custom_start_that_is_not_in_the_future_is_sent_alone(start: int):
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.CUSTOM, start=start))

    assert payload(presence)["timestamps"] == {"start": start}


def test_a_future_custom_start_without_an_end_counts_down_to_it():
    now = MOMENTS["now"]
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.CUSTOM, start=now + 60))

    assert payload(presence)["timestamps"] == {"start": MOMENTS["updated"], "end": now + 60}


def test_a_future_custom_start_gives_the_same_span_at_every_refresh():
    now = MOMENTS["now"]
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.CUSTOM, start=now + 60))

    first = to_payload(presence, **MOMENTS)["timestamps"]
    later = to_payload(presence, **{**MOMENTS, "now": now + 15})["timestamps"]

    assert first == later


@pytest.mark.parametrize("start", [500, MOMENTS["now"] + 60])
def test_a_custom_start_with_an_end_is_sent_unchanged(start: int):
    end = start + 60
    presence = Presence(timestamps=Timestamps(mode=TimestampMode.CUSTOM, start=start, end=end))

    assert payload(presence)["timestamps"] == {"start": start, "end": end}


def test_the_small_image_is_sent_with_its_text_and_url():
    image = Asset(key="badge", text="Level 5", url="https://example.com/badge")

    assert payload(Presence(small_image=image))["assets"] == {
        "small_image": "badge",
        "small_text": "Level 5",
        "small_url": "https://example.com/badge",
    }


@pytest.mark.parametrize("button", [Button(label="Repo"), Button(url="https://example.com")])
def test_a_button_without_a_label_or_url_is_not_sent(button: Button):
    assert "buttons" not in payload(Presence(buttons=[button]))


def test_buttons_keep_their_order():
    buttons = [
        Button(label="Second", url="https://example.com/2"),
        Button(label="First", url="https://example.com/1"),
    ]

    assert payload(Presence(buttons=buttons))["buttons"] == [
        {"label": "Second", "url": "https://example.com/2"},
        {"label": "First", "url": "https://example.com/1"},
    ]


def test_party_needs_a_maximum():
    assert "party" not in payload(Presence(party=Party(size=2)))
    assert payload(Presence(party=Party(size=2, maximum=5)))["party"] == {"size": [2, 5]}


def test_the_default_status_display_is_left_out():
    assert "status_display_type" not in payload(Presence(status_display=StatusDisplay.NAME))
