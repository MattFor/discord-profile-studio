import math

from PIL import Image, ImageDraw

# Pillow draws hard edges, so shapes are drawn larger and scaled down
SCALE = 4
TEETH = 8
# Of the gear's radius, up to where its teeth begin
ROOT = 0.83
# Height of a brush stroke, and where its even part begins and ends
STROKE = 6
STROKE_START = 10
STROKE_END = 18

type Point = tuple[float, float]


# A plate with its corners cut off at 45 degrees
def plate(  # noqa: PLR0913, PLR0917
    width: int, height: int, cut: int, fill: str, border: str | None = None, line: int = 1
) -> Image.Image:
    image, draw = _sheet(width, height)
    edge = 0 if border is None else line * SCALE
    corner = float(cut * SCALE)
    area = (width * SCALE, height * SCALE)

    if border is not None:
        draw.polygon(_plate(*area, 0, corner), fill=border)

    # The line keeps its width along the cuts
    draw.polygon(_plate(*area, edge, max(corner - edge * (2 - math.sqrt(2)), 0)), fill=fill)
    return _shrink(image)


# Pillow draws the last pixel too, so the far sides end one before the size
def _plate(width: int, height: int, edge: int, cut: float) -> list[Point]:
    left, top, right, bottom = edge, edge, width - 1 - edge, height - 1 - edge
    return [
        (left + cut, top),
        (right - cut, top),
        (right, top + cut),
        (right, bottom - cut),
        (right - cut, bottom),
        (left + cut, bottom),
        (left, bottom - cut),
        (left, top + cut),
    ]


# The gear of the app's icon
def gear(side: int, fill: str) -> Image.Image:
    image, draw = _sheet(side, side)
    middle = (side * SCALE - 1) / 2
    points: list[Point] = []

    for tooth in range(TEETH):
        for turn, reach in ((-0.31, ROOT), (-0.2, 1), (0.2, 1), (0.31, ROOT)):
            angle = 2 * math.pi * (tooth + turn) / TEETH
            points.append(
                (
                    middle + middle * reach * math.cos(angle),
                    middle + middle * reach * math.sin(angle),
                )
            )

    draw.polygon(points, fill=fill)
    root = middle * ROOT
    draw.ellipse((middle - root, middle - root, middle + root, middle + root), fill=fill)
    return _shrink(image)


def disc(side: int, fill: str) -> Image.Image:
    image, draw = _sheet(side, side)
    draw.ellipse((0, 0, side * SCALE - 1, side * SCALE - 1), fill=fill)
    return _shrink(image)


# One pull of a brush from left to right, which runs dry at its end
def stroke(width: int, colour: str) -> Image.Image:
    image, draw = _sheet(width, STROKE)
    left = [(0.4, 3.4), (1.6, 1.9), (4, 1.2), (STROKE_START, 1)]
    right = [
        *((width - 16, 1), (width - 7, 1.3), (width - 1, 2.1), (width - 5, 2.7)),
        *((width - 0.3, 3.3), (width - 9, 3.7), (width - 3, 4.5), (width - 13, 4.6)),
        (width - 18, 4.9),
    ]
    under = [(STROKE_START, 4.9), (4.5, 5.1), (1.4, 4.7)]
    points = [(x * SCALE, y * SCALE) for x, y in (*left, *right, *under)]
    draw.polygon(points, fill=colour)
    return _shrink(image)


# Repeats the middle in both directions, quicker than drawing a large shape
def stretched(image: Image.Image, width: int, height: int, edge: int) -> Image.Image:
    for size in (width, height):
        # Turned on its side, so each pass repeats one row
        image = image.transpose(Image.Transpose.TRANSPOSE)
        across, old = image.size
        grown = image.crop((0, edge, across, edge + 1)).resize((across, size))
        grown.paste(image.crop((0, 0, across, edge)), (0, 0))
        grown.paste(image.crop((0, old - edge, across, old)), (0, size - edge))
        image = grown

    return image


# One row of tiles, then that row over the whole height
def tiled(tile: Image.Image, width: int, height: int) -> Image.Image:
    row = Image.new(tile.mode, (width, tile.height))

    for x in range(0, width, tile.width):
        row.paste(tile, (x, 0))

    sheet = Image.new(tile.mode, (width, height))

    for y in range(0, height, tile.height):
        sheet.paste(row, (0, y))

    return sheet


# The arrow of a drop-down, centred in the image
def chevron(width: int, height: int, colour: str, line: float = 1.6) -> Image.Image:
    image, draw = _sheet(width, height)
    x, y = width * SCALE / 2, height * SCALE / 2
    reach = 4 * SCALE
    points = [(x - reach, y - reach / 2), (x, y + reach / 2), (x + reach, y - reach / 2)]
    draw.line(points, fill=colour, width=round(line * SCALE), joint="curve")
    return _shrink(image)


def _sheet(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def _shrink(image: Image.Image) -> Image.Image:
    size = (image.width // SCALE, image.height // SCALE)
    return image.resize(size, Image.Resampling.BOX)
