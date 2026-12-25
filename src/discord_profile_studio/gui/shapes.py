from PIL import Image, ImageDraw

# Pillow draws hard edges, so shapes are drawn larger and scaled down
SCALE = 4


def rounded(  # noqa: PLR0913, PLR0917
    width: int, height: int, radius: int, fill: str, border: str | None = None, line: int = 1
) -> Image.Image:
    image, draw = _sheet(width, height)
    edge = 0 if border is None else line * SCALE
    corner = radius * SCALE
    right, bottom = width * SCALE - 1, height * SCALE - 1

    if border is not None:
        draw.rounded_rectangle((0, 0, right, bottom), corner, fill=border)

    draw.rounded_rectangle(
        (edge, edge, right - edge, bottom - edge), max(corner - edge, 0), fill=fill
    )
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
