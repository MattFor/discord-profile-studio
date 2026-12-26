# Draws every icon in src/discord_profile_studio/assets/icons: make icons
import io
from pathlib import Path

import cairosvg
from PIL import Image

OUT = Path(__file__).parents[1] / "src/discord_profile_studio/assets/icons"

TILE, GLYPH, ONLINE, IDLE = "#3036a3", "#ffffff", "#57e08c", "#a9aee8"
# A D with a bite for the presence dot, on a 256 grid
D = (
    "M48 24H116A92 92 0 0 1 201.48 150.02A50 50 0 0 0 150.02 201.48A92 92 0 0 1 116 208H48"
    "A20 20 0 0 1 28 188V44A20 20 0 0 1 48 24ZM74 70V162H116A46 46 0 0 0 116 70Z"
)
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
SMALL = 48


def dot(colour: str, *, filled: bool) -> str:
    if filled:
        return f'<circle cx="200" cy="200" r="34" fill="{colour}"/>'

    return f'<circle cx="200" cy="200" r="26" fill="none" stroke="{colour}" stroke-width="16"/>'


def mark(glyph: str, presence: str, scale: float, *, filled: bool = True) -> str:
    # Around the middle of the mark, which is not the middle of the grid
    return (
        f'<g transform="translate(128 128) scale({scale}) translate(-131 -129)">'
        f'<path fill="{glyph}" fill-rule="evenodd" d="{D}"/>{dot(presence, filled=filled)}</g>'
    )


def draw(size: int, body: str) -> Image.Image:
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">{body}</svg>'
    data = cairosvg.svg2png(svg.encode(), output_width=size, output_height=size)
    return Image.open(io.BytesIO(data)).convert("RGBA")


# inset leaves the margin that macOS wants around the tile
def tile(scale: float, *, filled: bool = True, inset: float = 0) -> str:
    side = 256 - 2 * inset
    colour = ONLINE if filled else IDLE
    return (
        f'<rect x="{inset}" y="{inset}" width="{side}" height="{side}" rx="{side * 0.225}" '
        f'fill="{TILE}"/>{mark(GLYPH, colour, scale * side / 256, filled=filled)}'
    )


def main() -> None:
    # The mark fills more of the tile where there are few pixels
    draw(256, tile(0.72)).save(OUT / "icon.png", optimize=True)
    draw(32, tile(0.84)).save(OUT / "icon_small.png", optimize=True)
    draw(1024, tile(0.72, inset=25)).save(OUT / "icon_macos.png", optimize=True)

    sizes = [draw(size, tile(0.84 if size < SMALL else 0.72)) for size in ICO_SIZES]
    sizes[-1].save(
        OUT / "icon.ico", sizes=[(size, size) for size in ICO_SIZES], append_images=sizes[:-1]
    )

    for name, filled in (("connected", True), ("idle", False)):
        draw(64, tile(0.84, filled=filled)).save(OUT / f"tray_{name}.png", optimize=True)
        # Only the shape counts, macOS gives it the colour of the menu bar
        template = draw(44, mark("#000", "#000", 1, filled=filled))
        template.save(OUT / f"tray_{name}_template.png", optimize=True)


if __name__ == "__main__":
    main()
