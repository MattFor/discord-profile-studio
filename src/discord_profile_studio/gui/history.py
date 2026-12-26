import math
import time
from collections.abc import Mapping
from copy import deepcopy

from discord_profile_studio.core.language import tr
from discord_profile_studio.models.favourite import Favourite

# What an edit changes and a save writes
PARTS = {
    "presence": tr("Presence"),
    "widgets": tr("Widgets"),
    "profile": tr("Profile"),
    "tags": tr("Tags"),
}
# Changes closer together than this are one step, so typing is undone by the phrase
TYPING_S = 0.6
KEPT = 200

type Parts = Mapping[str, object]


def parts(favourite: Favourite) -> Parts:
    return {part: getattr(favourite, part) for part in PARTS}


def differing(a: Favourite, b: Favourite) -> list[str]:
    return [part for part in PARTS if getattr(a, part) != getattr(b, part)]


# The edits of the open favourite, for undo and redo
class History:
    def __init__(self, favourite: Favourite) -> None:
        self.start(favourite)

    def start(self, favourite: Favourite) -> None:
        self.steps: list[Parts] = [deepcopy(parts(favourite))]
        self.at: int = 0
        # When the last change came, to tell an edit from a deletion after it
        self.changed: float = -math.inf
        self.typing: bool = False

    def record(self, favourite: Favourite) -> None:
        now = parts(favourite)

        if now == self.steps[self.at]:
            return

        moment = time.monotonic()
        joined = self.typing and moment - self.changed < TYPING_S
        self.steps[self.at + (not joined) :] = [deepcopy(now)]
        del self.steps[:-KEPT]
        self.at = len(self.steps) - 1
        self.changed, self.typing = moment, True

    # What the favourite held that many steps on, None past either end
    def step(self, by: int) -> Parts | None:
        if not 0 <= self.at + by < len(self.steps):
            return None

        self.at += by
        self.changed, self.typing = time.monotonic(), False

        return deepcopy(self.steps[self.at])
