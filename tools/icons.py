# Draws every icon of the app and the extension from tools/icons/*.svg: make icons
import io
from pathlib import Path

import cairosvg
from PIL import Image, ImageChops, ImageOps

ROOT = Path(__file__).parents[1]
OUT = ROOT / "src/discord_profile_studio/assets/icons"

FULL, SMALL = (
    (ROOT / f"tools/icons/{name}.svg").read_text("utf-8") for name in ("icon", "icon_small")
)
TILE, ONLINE, IDLE = "#23263a", "#3dd68c", "#aeb6cc"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
# The tools behind the gear need this many pixels
DETAIL = 32


def draw(size: int, svg: str) -> Image.Image:
    data = cairosvg.svg2png(svg.encode(), output_width=size, output_height=size)
    return Image.open(io.BytesIO(data)).convert("RGBA")


def shape(size: int, body: str) -> Image.Image:
    return draw(size, f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">{body}</svg>')


# White becomes a hole, for macOS, which reads only the alpha
def template(image: Image.Image) -> Image.Image:
    ink = image.getchannel("R").point(lambda red: 255 - max(0, red - 88) * 255 // 167)
    black = Image.new("RGBA", image.size, "black")
    black.putalpha(ImageChops.multiply(image.getchannel("A"), ink))
    return black


def tray(size: int, *, connected: bool, plain: bool = False) -> Image.Image:
    image = draw(size, SMALL)

    if plain:
        image = template(image)

    gap = shape(size, '<circle cx="200" cy="200" r="66"/>').getchannel("A")
    image.putalpha(ImageChops.subtract(image.getchannel("A"), gap))
    colour = "#000" if plain else ONLINE if connected else IDLE
    dot = (
        f'<circle cx="200" cy="200" r="50" fill="{colour}"/>'
        if connected
        else f'<circle cx="200" cy="200" r="39" fill="none" stroke="{colour}" stroke-width="22"/>'
    )
    return Image.alpha_composite(image, shape(size, dot))


# On a tile with the margin that the icons of macOS have
def macos(size: int = 1024) -> Image.Image:
    image = shape(size, f'<rect x="25" y="25" width="206" height="206" rx="46" fill="{TILE}"/>')
    inner = draw(size * 168 // 256, FULL)
    image.alpha_composite(inner, ((size - inner.width) // 2, (size - inner.height) // 2))
    return image


def main() -> None:
    draw(256, FULL).save(OUT / "icon.png", optimize=True)
    draw(32, SMALL).save(OUT / "icon_small.png", optimize=True)
    macos().save(OUT / "icon_macos.png", optimize=True)
    draw(64, SMALL).save(ROOT / "extension/icon.png", optimize=True)
    # The Chrome Web Store asks for a margin of 16 pixels
    ImageOps.expand(draw(96, FULL), 16).save(ROOT / "extension/icon_128.png", optimize=True)

    # The small pictures of the extension, which Discord takes from the website and cuts to a circle
    for name in ("loop", "loop-one", "shuffle"):
        svg = (ROOT / f"tools/icons/{name}.svg").read_text("utf-8")
        draw(512, svg).save(ROOT / f"site/images/{name}.png", optimize=True)

    sizes = [draw(size, SMALL if size < DETAIL else FULL) for size in ICO_SIZES]
    sizes[-1].save(
        OUT / "icon.ico", sizes=[(size, size) for size in ICO_SIZES], append_images=sizes[:-1]
    )

    for name, connected in (("connected", True), ("idle", False)):
        tray(64, connected=connected).save(OUT / f"tray_{name}.png", optimize=True)
        tray(44, connected=connected, plain=True).save(
            OUT / f"tray_{name}_template.png", optimize=True
        )


if __name__ == "__main__":
    main()
