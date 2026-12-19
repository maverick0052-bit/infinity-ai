"""The gem cut-out tool on a made-up photo: six shaded gems on white, in shuffled order."""
import pytest
from PIL import Image, ImageDraw

from tools.cut_stones import cut

COLOURS = {"time": (39, 174, 96), "reality": (214, 48, 49), "mind": (245, 197, 24),
           "space": (46, 134, 222), "soul": (242, 140, 40), "power": (142, 68, 173)}


@pytest.mark.parametrize("background", ["white", "black"])
def test_cuts_six_named_transparent_gems(tmp_path, background):
    photo = Image.new("RGB", (900, 300), background)
    draw = ImageDraw.Draw(photo)
    for n, (stone, (r, g, b)) in enumerate(COLOURS.items()):
        x = 30 + n * 145
        draw.polygon([(x + 50, 80), (x + 110, 130), (x + 50, 230), (x - 10, 130)], fill=(r, g, b))
        draw.polygon([(x + 50, 80), (x + 110, 130), (x + 50, 140)], fill=(min(r + 50, 255), min(g + 50, 255), min(b + 50, 255)))
    photo.save(tmp_path / "stones.png")
    named = cut(tmp_path / "stones.png", tmp_path)
    assert set(named) == set(COLOURS)
    for n, stone in enumerate(COLOURS):
        gem = Image.open(tmp_path / f"{stone}.png")
        assert named[stone] is not None and gem.mode == "RGBA"
        assert gem.getpixel((0, 0))[3] == 0  # the background corner became transparent
        centre = gem.getpixel((gem.width // 2, gem.height * 2 // 3))
        assert centre[3] == 255 and max(abs(c - t) for c, t in zip(centre, COLOURS[stone])) < 30
