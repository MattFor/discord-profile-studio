import pytest

from discord_profile_studio.gui import shapes

FILL = (0x12, 0x13, 0x17, 255)
BORDER = (0x58, 0x65, 0xF2, 255)


def test_a_rounded_box_has_the_asked_size_and_transparent_corners():
    image = shapes.rounded(40, 30, 10, "#121317")

    assert image.mode == "RGBA"
    assert image.size == (40, 30)
    assert [image.getpixel(at) for at in ((0, 0), (39, 0), (0, 29), (39, 29))] == [(0, 0, 0, 0)] * 4
    assert image.getpixel((20, 15)) == FILL
    assert image.getpixel((20, 0)) == FILL


@pytest.mark.parametrize("line", [1, 2])
def test_the_border_is_as_wide_as_asked(line: int):
    image = shapes.rounded(40, 30, 10, "#121317", "#5865f2", line)

    column = [image.getpixel((20, y)) for y in range(30)]
    assert column == [BORDER] * line + [FILL] * (30 - 2 * line) + [BORDER] * line


def test_the_corners_are_smooth():
    alphas = set(shapes.rounded(40, 40, 10, "#121317").getchannel("A").tobytes())

    assert alphas > {0, 255}


def test_no_radius_gives_a_full_rectangle():
    assert shapes.rounded(8, 8, 0, "#121317").getcolors() == [(64, FILL)]


def test_a_chevron_is_centred_and_points_down():
    alpha = shapes.chevron(28, 12, "#5865f2").getchannel("A")

    box = alpha.getbbox()
    assert box is not None
    assert box[0] + box[2] == 28
    assert alpha.crop((0, 0, 28, 4)).getpixel((14, 0)) == 0
    assert alpha.getpixel((14, 7)) != 0


def test_a_stretched_shape_equals_one_drawn_at_that_size():
    look = ("#25272e", "#5865f2", 2)

    small = shapes.rounded(22, 22, 10, *look)

    assert shapes.stretched(small, 90, 40, 10) == shapes.rounded(90, 40, 10, *look)
