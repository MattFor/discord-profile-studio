import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from discord_profile_studio.core.validation import validate_presence
from discord_profile_studio.models.presence import Asset, Presence

# Longer is a live stream: it has no end, and some players send the largest number for it
LONGEST = 7 * 24 * 3600

# A browser plays any page, private ones too. Its extension asks for each site
_BROWSER = re.compile(
    r"\bchrom(e|ium)\b|msedge|microsoft.?edge|\bedge\b|\bbrave|\bopera(stable|\b)|vivaldi|firefox|waterfox"
    r"|librewolf|mozilla|floorp|epiphany|browser",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Track:
    player: str
    title: str = ""
    artist: str = ""
    album: str = ""
    # An https link, Discord loads nothing else
    artwork: str = ""
    # Seconds of the media, None when the player does not tell
    position: float | None = None
    length: float | None = None
    speed: float = 1.0
    playing: bool = True


# The players of this system. Made, asked and closed on one thread
class Players(ABC):
    def __init__(self) -> None:
        self._started: list[str] = []

    # What each player has open, playing or paused, under a key that stays the same
    @abstractmethod
    def tracks(self) -> dict[str, Track]: ...

    @abstractmethod
    def close(self) -> None: ...

    # Of several players that play, the one that started last
    def playing(self) -> Track | None:
        tracks = {key: track for key, track in self.tracks().items() if track.playing}
        kept = [key for key in self._started if key in tracks]
        self._started = kept + [key for key in tracks if key not in kept]
        return tracks[self._started[-1]] if self._started else None


def is_browser(*names: str) -> bool:
    return any(_BROWSER.search(name) for name in names)


# Players send wrong types and missing values, so each value goes through one of these
def text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def seconds(value: object, unit: int = 1) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None

    return value / unit if 0 <= value / unit < LONGEST else None


def artwork(value: object) -> str:
    link = text(value)
    problems = validate_presence(Presence(large_image=Asset(key=link)))
    return link if link.startswith("https://") and "large_image.key" not in problems else ""
