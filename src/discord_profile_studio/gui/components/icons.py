import math
from itertools import pairwise
from typing import Final

from PIL import Image, ImageDraw

SCALE: Final[int] = 4
# Icons are described on a square of this many units
GRID: Final[int] = 24
LINE: Final[float] = 1.8
PLUS: Final[str] = "plus"
FOLD: Final[str] = "fold"
UNFOLD: Final[str] = "unfold"
SEARCH: Final[str] = "search"
TICK: Final[str] = "tick"
ALERT: Final[str] = "alert"
QUESTION: Final[str] = "question"
INFORMATION: Final[str] = "information"

type Point = tuple[float, float]
type Path = list[Point]


# Degrees run clockwise from the right
def _arc(x: float, y: float, radius: float, start: float, end: float) -> Path:
    steps = 32
    angles = [math.radians(start + (end - start) * i / steps) for i in range(steps + 1)]
    return [(x + radius * math.cos(a), y + radius * math.sin(a)) for a in angles]


def _box(left: float, top: float, right: float, bottom: float, radius: float) -> Path:
    path = [
        *_arc(right - radius, top + radius, radius, -90, 0),
        *_arc(right - radius, bottom - radius, radius, 0, 90),
        *_arc(left + radius, bottom - radius, radius, 90, 180),
        *_arc(left + radius, top + radius, radius, 180, 270),
    ]
    return [*path, path[0]]


# A cubic Bezier curve
def _curve(a: Point, b: Point, c: Point, d: Point) -> Path:
    def at(t: float, axis: int) -> float:
        s = 1 - t
        return s**3 * a[axis] + 3 * s * s * t * b[axis] + 3 * s * t * t * c[axis] + t**3 * d[axis]

    return [(at(i / 16, 0), at(i / 16, 1)) for i in range(17)]


# A path of one point is a dot
ICONS: Final[dict[str, list[Path]]] = {
    "application": [
        _box(3, 6, 21, 18, 4),
        [(8, 10), (8, 14)],
        [(6, 12), (10, 12)],
        [(15.5, 12)],
        [(18, 12)],
    ],
    "text": [[(4, 6), (20, 6)], [(4, 12), (20, 12)], [(4, 18), (13, 18)]],
    "images": [
        _box(3, 4, 21, 20, 2),
        [(3, 17), (9, 11), (14, 16), (17, 13), (21, 17)],
        [(15.5, 8.5)],
    ],
    "party": [
        _arc(9, 8, 3.5, 0, 360),
        [
            *_curve((2.5, 20), (2.5, 16), (5.5, 14), (9, 14)),
            *_curve((9, 14), (12.5, 14), (15.5, 16), (15.5, 20)),
        ],
        _arc(14.7, 8.25, 3.5, -68, 68),
        _curve((18, 14.5), (20.5, 15.3), (21.5, 17.3), (21.5, 20)),
    ],
    "time": [_arc(12, 12, 9, 0, 360), [(12, 7), (12, 12), (15.5, 14)]],
    "buttons": [_box(3, 4, 21, 14, 2), [(12, 10), (14, 21), (16.2, 17), (20.5, 16), (12, 10)]],
    # Two sheets, one in front of the other
    "when": [
        _arc(12, 12, 8.5, 30, 180),
        _arc(12, 12, 8.5, 210, 360),
        [(19.4, 2.8), (19.4, 7.8), (14.6, 7.8)],
        [(4.6, 21.2), (4.6, 16.2), (9.4, 16.2)],
    ],
    "copy": [_box(8, 8, 21, 21, 2), [(16, 4.5), (16, 3), (3, 3), (3, 16), (4.5, 16)]],
    # A drop of paint
    "colours": [
        [
            *_curve((12, 3), (12, 3), (5, 10), (5, 14.5)),
            *_curve((5, 14.5), (5, 18.5), (8, 21), (12, 21)),
            *_curve((12, 21), (16, 21), (19, 18.5), (19, 14.5)),
            *_curve((19, 14.5), (19, 10), (12, 3), (12, 3)),
        ],
        _arc(12, 14, 4, 20, 80),
    ],
    "screen": [_box(3, 4, 21, 16, 2), [(8, 20.5), (16, 20.5)]],
    "hourglass": [
        [(5, 3), (19, 3)],
        [(5, 21), (19, 21)],
        [(7, 3), (7, 7), (17, 17), (17, 21)],
        [(17, 3), (17, 7), (7, 17), (7, 21)],
    ],
    "music": [
        [(9, 17.5), (9, 5), (20, 3), (20, 15.5)],
        _arc(6.5, 17.5, 2.5, 0, 360),
        _arc(17.5, 15.5, 2.5, 0, 360),
    ],
    PLUS: [[(12, 5), (12, 19)], [(5, 12), (19, 12)]],
    FOLD: [[(16.5, 3.5), (7.5, 12), (16.5, 20.5)]],
    UNFOLD: [[(7.5, 3.5), (16.5, 12), (7.5, 20.5)]],
    ALERT: [[(12, 3), (12, 14.5)], [(12, 20.5)]],
    INFORMATION: [[(12, 3.5)], [(12, 9.5), (12, 21)]],
    QUESTION: [
        [*_arc(12, 8, 4.8, -180, 60), (12, 14.5)],
        [(12, 20.5)],
    ],
    TICK: [[(4, 13), (9.5, 18.5), (20.5, 6.5)]],
    SEARCH: [_arc(10.5, 10.5, 6.5, 0, 360), [(15.3, 15.3), (20.5, 20.5)]],
}
# The pointer on the button is solid
FILLED: Final[dict[str, int]] = {"buttons": 1}


def draw(name: str, size: int, colour: str) -> Image.Image:
    image = Image.new("RGBA", (size * SCALE, size * SCALE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    unit = size * SCALE / GRID
    reach = LINE * unit / 2

    for index, path in enumerate(ICONS[name]):
        points = [(x * unit, y * unit) for x, y in path]

        if FILLED.get(name) == index:
            pen.polygon(points, fill=colour)

        for start, end in pairwise(points):
            pen.line((start, end), fill=colour, width=round(2 * reach))

        # Round ends and corners
        for x, y in points:
            pen.ellipse((x - reach, y - reach, x + reach, y + reach), fill=colour)

    return image.resize((size, size), Image.Resampling.BOX)
