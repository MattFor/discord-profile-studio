# The players of Windows, from the media sessions behind its volume and lock screen controls
import re
from datetime import UTC, datetime, timedelta
from typing import Any, override

from winrt.runtime import (  # pyright: ignore[reportMissingImports]
    ApartmentType,
    init_apartment,
)
from winrt.windows.foundation import AsyncStatus  # pyright: ignore[reportMissingImports]
from winrt.windows.media.control import (  # pyright: ignore[reportMissingImports]
    GlobalSystemMediaTransportControlsSessionManager as Manager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)

from discord_profile_studio.core.exceptions import PlayerError
from discord_profile_studio.core.logging import get
from discord_profile_studio.players.base import Players, Track, is_browser, seconds, text

TIMEOUT = 2.0
# Firefox and its forks have a hash of their folder as their name
MOZILLA = re.compile(r"[0-9A-F]{8,16}")
# Windows counts from 1601, which stands for a time that was never set
UNSET = datetime(1970, 1, 1, tzinfo=UTC)

log = get(__name__)


class WindowsPlayers(Players):
    def __init__(self) -> None:
        super().__init__()

        try:
            # Never undone: objects that Python frees later still need it
            init_apartment(ApartmentType.MULTI_THREADED)
            self._manager: Any = _result(Manager.request_async())
        except OSError as e:
            msg = f"Windows does not tell what plays: {e}"
            raise PlayerError(msg) from e

    @override
    def tracks(self) -> dict[str, Track]:
        found: dict[str, Track] = {}

        try:
            sessions = list(self._manager.get_sessions())
        except OSError as e:
            msg = f"Windows does not tell what plays: {e}"
            raise PlayerError(msg) from e

        for session in sessions:
            try:
                app = text(session.source_app_user_model_id)
                track = _track(session, app)
            except OSError as e:
                log.debug("a player closed or did not answer: %s", e)
                continue

            # Two windows of one player have the same name
            if track is not None and not (app in found and found[app].playing):
                found[app] = track

        return found

    @override
    def close(self) -> None:
        self._manager = None


def _track(session: Any, app: str) -> Track | None:
    info = session.get_playback_info()
    status = info.playback_status

    if status not in {PlaybackStatus.PLAYING, PlaybackStatus.PAUSED}:
        return None

    if is_browser(app) or MOZILLA.fullmatch(app):
        return None

    media = _result(session.try_get_media_properties_async())
    playing = status == PlaybackStatus.PLAYING
    speed = seconds(info.playback_rate) or 1.0
    position, length = _times(session.get_timeline_properties(), speed if playing else 0.0)
    return Track(
        player=re.split(r"[!\\]", app)[-1].removesuffix(".exe"),
        title=text(media.title),
        artist=text(media.artist),
        album=text(media.album_title),
        position=position,
        length=length,
        speed=speed,
        playing=playing,
    )


# The position is as old as its last update
def _times(timeline: Any, speed: float) -> tuple[float | None, float | None]:
    updated: datetime = timeline.last_updated_time

    if updated < UNSET:
        return None, None

    start: timedelta = timeline.start_time
    length = seconds((timeline.end_time - start).total_seconds())
    age = max(0.0, (datetime.now(UTC) - updated).total_seconds())
    position = (timeline.position - start).total_seconds() + age * speed
    return seconds(min(position, length) if length else position), length


def _result(operation: Any) -> Any:
    if operation.wait(TIMEOUT) != AsyncStatus.COMPLETED:
        msg = "no answer in time"
        raise TimeoutError(msg)

    return operation.get_results()
