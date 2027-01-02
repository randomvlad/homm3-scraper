import pytest
from PIL import Image

from homm3_scraper.images import gif_durations, merge_images, set_dpi, webp_to_gif


def test_set_dpi(tmp_path):
    path = tmp_path / "image.png"
    Image.new("RGB", (2, 2), "red").save(path, dpi=(300, 300))
    set_dpi(path)
    with Image.open(path) as image:
        assert image.info["dpi"] == pytest.approx((72, 72), abs=0.1)
        assert image.getpixel((0, 0)) == (255, 0, 0)
    data = path.read_bytes()
    set_dpi(path)
    assert path.read_bytes() == data


def test_set_dpi_keeps_a_file_that_is_no_png(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"<html>")
    set_dpi(path)
    assert path.read_bytes() == b"<html>"


def test_webp_to_gif(tmp_path):
    path = tmp_path / "image.webp"
    frames = [Image.new("RGBA", (4, 4), color) for color in ("red", "blue", (0, 0, 0, 0))]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, lossless=True)
    gif = webp_to_gif(path)
    assert gif == tmp_path / "image.gif"
    with Image.open(gif) as image:
        assert image.n_frames == 3
        assert image.convert("RGBA").getpixel((0, 0)) == (255, 0, 0, 255)
        image.seek(2)
        assert image.convert("RGBA").getpixel((0, 0))[3] == 0


def test_still_webp_is_not_converted(tmp_path):
    path = tmp_path / "image.webp"
    Image.new("RGB", (4, 4)).save(path)
    assert webp_to_gif(path) is None
    assert webp_to_gif(tmp_path / "missing.webp") is None


def test_gif_durations_keep_the_total():
    assert gif_durations([167, 166, 167]) == [170, 160, 170]


def test_merge_images(tmp_path):
    background, foreground, dest = (tmp_path / f"{name}.png" for name in "abc")
    Image.new("RGB", (4, 4), "red").save(background)
    Image.new("RGB", (2, 2), "blue").save(foreground)
    assert merge_images(background, foreground, dest)
    with Image.open(dest) as image:
        # Centered, at the bottom.
        row = [image.convert("RGB").getpixel((x, 3)) for x in range(4)]
        assert row == [(255, 0, 0), (0, 0, 255), (0, 0, 255), (255, 0, 0)]
        assert image.convert("RGB").getpixel((1, 0)) == (255, 0, 0)
    assert not merge_images(background, tmp_path / "missing.png", dest)
