import math
from itertools import pairwise
from typing import cast

import pytest
from PIL import Image

from discord_profile_studio.gui import shapes

FILL = (0x12, 0x13, 0x17, 255)
BORDER = (0x58, 0x65, 0xF2, 255)


def test_a_plate_has_the_asked_size_and_transparent_corners():
    image = shapes.plate(40, 30, 10, "#121317")

    assert image.mode == "RGBA"
    assert image.size == (40, 30)
    assert [image.getpixel(at) for at in ((0, 0), (39, 0), (0, 29), (39, 29))] == [(0, 0, 0, 0)] * 4
    assert image.getpixel((20, 15)) == FILL
    assert image.getpixel((20, 0)) == FILL


@pytest.mark.parametrize("line", [1, 2])
def test_the_border_is_as_wide_as_asked(line: int):
    image = shapes.plate(40, 30, 10, "#121317", "#5865f2", line)

    column = [image.getpixel((20, y)) for y in range(30)]
    assert column == [BORDER] * line + [FILL] * (30 - 2 * line) + [BORDER] * line


def test_the_cuts_are_smooth():
    alphas = set(shapes.plate(40, 40, 10, "#121317").getchannel("A").tobytes())

    assert alphas > {0, 255}


def test_no_cut_gives_a_full_rectangle():
    assert shapes.plate(8, 8, 0, "#121317").getcolors() == [(64, FILL)]


def test_a_chevron_is_centred_and_points_down():
    alpha = shapes.chevron(28, 12, "#5865f2").getchannel("A")

    box = alpha.getbbox()
    assert box is not None
    assert box[0] + box[2] == 28
    assert alpha.crop((0, 0, 28, 4)).getpixel((14, 0)) == 0
    assert alpha.getpixel((14, 7)) != 0


def test_a_stretched_shape_equals_one_drawn_at_that_size():
    look = ("#25272e", "#5865f2", 2)

    small = shapes.plate(24, 24, 10, *look)

    # The line along a cut ends a little after it
    assert shapes.stretched(small, 90, 40, 11) == shapes.plate(90, 40, 10, *look)


def test_a_plate_loses_its_corners_at_45_degrees():
    alpha = shapes.plate(40, 40, 10, "#121317").getchannel("A")

    # The middle of the cut, just outside and just inside of it
    assert alpha.getpixel((3, 3)) == 0
    assert alpha.getpixel((6, 6)) == 255


def test_a_gear_has_eight_teeth():
    side = 80
    alpha = shapes.gear(side, "#5865f2").getchannel("A")
    middle, reach = side / 2, side / 2 * 0.94
    around: list[bool] = []

    for angle in range(360):
        turn = math.radians(angle)
        at = middle + reach * math.cos(turn), middle + reach * math.sin(turn)
        around.append(cast("int", alpha.getpixel((int(at[0]), int(at[1])))) > 127)

    assert sum(now != before for before, now in pairwise([around[-1], *around])) == 16
    assert alpha.getpixel((40, 40)) == 255


def test_a_brush_stroke_runs_dry_at_its_end():
    alpha = shapes.stroke(80, "#3dd68c").getchannel("A")
    inked = [sum(alpha.crop((x, 0, x + 1, shapes.STROKE)).tobytes()) for x in range(80)]

    assert alpha.size == (80, shapes.STROKE)
    assert len(set(inked[shapes.STROKE_START : -shapes.STROKE_END])) == 1
    assert inked[-1] < inked[-shapes.STROKE_END] / 2


def test_tiles_cover_the_whole_sheet():
    tile = Image.new("RGB", (4, 4), "#121317")
    tile.putpixel((1, 1), (255, 255, 255))

    sheet = shapes.tiled(tile, 10, 7)

    assert sheet.size == (10, 7)
    assert [sheet.getpixel(at) for at in ((1, 1), (9, 5))] == [(255, 255, 255)] * 2
    assert sheet.getpixel((0, 6)) == (0x12, 0x13, 0x17)
