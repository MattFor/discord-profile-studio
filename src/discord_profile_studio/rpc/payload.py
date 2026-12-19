from datetime import UTC, datetime
from typing import Any

from discord_profile_studio.models.presence import Presence, StatusDisplay, TimestampMode


def _midnight(now: int) -> int:
    today = datetime.fromtimestamp(now, UTC).astimezone()
    return int(today.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def _timestamps(presence: Presence, moments: dict[TimestampMode, int], now: int) -> dict[str, int]:
    timestamps = presence.timestamps

    if timestamps.mode is TimestampMode.CUSTOM:
        start, end = timestamps.start, timestamps.end
        if start is not None and start > now and end is None:
            # The apply time, not now: a start that moves would restart the bar at each refresh
            return {"start": moments[TimestampMode.SINCE_UPDATE], "end": start}

        span = {"start": start, "end": end}
        return {key: value for key, value in span.items() if value is not None}

    start = moments.get(timestamps.mode)
    return {} if start is None else {"start": start}


def to_payload(
    presence: Presence,
    *,
    started: int,
    connected: int,
    updated: int,
    now: int,
) -> dict[str, Any]:
    moments = {
        TimestampMode.SINCE_START: started,
        TimestampMode.SINCE_CONNECT: connected,
        TimestampMode.SINCE_UPDATE: updated,
        TimestampMode.LOCAL_TIME: _midnight(now),
    }
    large, small = presence.large_image, presence.small_image
    activity: dict[str, Any] = {
        "type": presence.activity_type.value,
        "name": presence.name,
        "details": presence.details,
        "details_url": presence.details_url,
        "state": presence.state,
        "state_url": presence.state_url,
        "timestamps": _timestamps(presence, moments, now),
        "assets": {
            key: value
            for key, value in {
                "large_image": large.key,
                "large_text": large.text,
                "large_url": large.url,
                "small_image": small.key,
                "small_text": small.text,
                "small_url": small.url,
            }.items()
            if value
        },
        "buttons": [
            {"label": button.label, "url": button.url}
            for button in presence.buttons
            if button.label and button.url
        ],
    }

    if presence.status_display is not StatusDisplay.NAME:
        activity["status_display_type"] = presence.status_display.value

    if presence.party.maximum:
        activity["party"] = {"size": [presence.party.size, presence.party.maximum]}

    # Discord rejects empty strings, objects and lists, so leave them out
    return {key: value for key, value in activity.items() if value or key == "type"}
