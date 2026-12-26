import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Final, cast

from discord_profile_studio.core.logging import get
from discord_profile_studio.core.paths import write_private
from discord_profile_studio.system.monitors import Rect

PADDING: Final[int] = 8
SASH: Final[int] = 6

FAVOURITES_WIDTH: Final[int] = 240
FAVOURITES_MIN_WIDTH: Final[int] = 190
# What is left of the favourites while they are folded: the button that brings them back
FOLDED_WIDTH: Final[int] = 44
EDITOR_MIN_WIDTH: Final[int] = 540
# The preview asks for its own width, this is the floor when it asks for less
PREVIEW_MIN_WIDTH: Final[int] = 340

WINDOW_WIDTH: Final[int] = 1320
WINDOW_HEIGHT: Final[int] = 780
MIN_HEIGHT: Final[int] = 440
# A saved position counts while this much of the window's top edge is on the screen
ON_SCREEN: Final[int] = 100

log = get(__name__)

type Minimums = tuple[int, int, int]


def min_width(minimums: Minimums, sash: int = SASH) -> int:
    return sum(minimums) + 2 * sash + 2 * PADDING


# Side pane widths for a total width: the editor keeps its minimum and takes the rest, the
# sides give way in proportion to how far each sits above its own minimum
def fit(
    total: int,
    favourites: int,
    preview: int,
    minimums: Minimums,
    sash: int = SASH,
) -> tuple[int, int]:
    favourites_min, editor_min, preview_min = minimums
    favourites, preview = max(favourites, favourites_min), max(preview, preview_min)
    excess = favourites + preview - (total - 2 * sash - editor_min)
    spare_favourites, spare_preview = favourites - favourites_min, preview - preview_min
    spare = spare_favourites + spare_preview

    if excess > 0 and spare > 0:
        cut = min(excess, spare)
        cut_favourites = round(cut * spare_favourites / spare)
        favourites -= cut_favourites
        preview -= cut - cut_favourites

    return favourites, preview


# Sash positions after a drag: only the dragged sash gives way to a pane's minimum
def clamp(
    total: int,
    positions: tuple[int, int],
    minimums: Minimums,
    sash: int = SASH,
) -> tuple[int, int]:
    favourites_min, editor_min, preview_min = minimums
    first, second = positions
    first = max(first, favourites_min)
    second = min(second, total - sash - preview_min)
    second = max(second, first + sash + editor_min)
    first = min(first, second - sash - editor_min)
    return max(first, 0), second


@dataclass(slots=True)
class WindowLayout:
    width: int = WINDOW_WIDTH
    height: int = WINDOW_HEIGHT
    x: int | None = None
    y: int | None = None
    maximised: bool = False
    folded: bool = True
    favourites: int = FAVOURITES_WIDTH
    # 0 leaves the preview at the width it asks for
    preview: int = 0
    # Whether the quick guide has been shown
    guided: bool = False

    def geometry(
        self,
        screen: tuple[int, int],
        minimum: tuple[int, int],
        monitors: Sequence[Rect] | None = None,
    ) -> str:
        bounds = list(monitors) if monitors else [(0, 0, screen[0], screen[1])]

        if self.x is not None and self.y is not None:
            for left, top, right, bottom in bounds:
                width = max(minimum[0], min(self.width, right - left))
                height = max(minimum[1], min(self.height, bottom - top))

                # A monitor unplugged since the last run must not leave the window out of reach
                if (
                    left + ON_SCREEN - width <= self.x <= right - ON_SCREEN
                    and top <= self.y < bottom
                ):
                    return f"{width}x{height}+{self.x}+{self.y}"

        width = max(minimum[0], min(self.width, screen[0]))
        height = max(minimum[1], min(self.height, screen[1]))
        return f"{width}x{height}"


def _accepts(name: str, value: object) -> bool:
    if name in {"x", "y"}:
        return value is None or type(value) is int

    if name in {"maximised", "folded", "guided"}:
        return type(value) is bool

    return type(value) is int and cast("int", value) >= 0


def load(path: Path) -> WindowLayout:
    layout = WindowLayout()

    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return layout
    except (OSError, ValueError) as e:
        log.warning("ignoring the saved window layout at %s: %s", path, e)
        return layout

    if not isinstance(data, dict):
        return layout

    # A file from before the quick guide is no first launch
    saved = {"guided": True} | cast("dict[str, object]", data)

    for entry in fields(WindowLayout):
        value = saved.get(entry.name)

        if entry.name in saved and _accepts(entry.name, value):
            setattr(layout, entry.name, value)

    return layout


# Losing the layout is not worth an error, the next run starts from the defaults
def save(path: Path, layout: WindowLayout) -> None:
    try:
        write_private(path, json.dumps(asdict(layout), indent=2) + "\n")
    except OSError as e:
        log.warning("could not save the window layout to %s: %s", path, e)
