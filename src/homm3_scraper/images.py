"""Convert animated WebP images to GIF, which the Alfred workflow shows animated (it shows
WebP as a still image)."""

import itertools
import logging
from pathlib import Path

from PIL import Image, ImageSequence, UnidentifiedImageError

RGB = tuple[int, int, int]

# Average color of the Alfred workflow's dark leather background, which the images are
# shown on. GIF pixels are either opaque or fully transparent, so translucent pixels, such
# as the shadows, are made opaque with the color they would have over this background.
LEATHER_BACKGROUND = (53, 33, 16)

# GIF palettes have 256 entries: the last one is kept for transparent pixels.
MAX_COLORS = 255
TRANSPARENT_INDEX = 255

logger = logging.getLogger(__name__)


def flatten(frame: Image.Image, background: RGB) -> tuple[Image.Image, Image.Image]:
    """Return the frame as RGB over the background, and the mask of its transparent pixels."""
    rgba = frame.convert("RGBA")
    flat = Image.new("RGBA", rgba.size, (*background, 255))
    flat.alpha_composite(rgba)
    transparent = rgba.getchannel("A").point(lambda alpha: 255 if alpha == 0 else 0, "1")
    return flat.convert("RGB"), transparent


def gif_durations(durations: list[int]) -> list[int]:
    """Round frame durations (ms) to the 10 ms steps of GIF, keeping the total length.

    E.g. [167, 166, 167] -> [170, 160, 170], where rounding each would give [170, 170, 170]
    (and Pillow, which rounds down, [160, 160, 160]).
    """
    ends = itertools.accumulate(durations)
    rounded = [round(end, -1) for end in ends]
    return [end - start for start, end in itertools.pairwise([0, *rounded])]


def webp_to_gif(src: Path, background: RGB = LEATHER_BACKGROUND) -> Path | None:
    """If src is an animated WebP, write it as a GIF next to it and return the GIF's path.

    Return None if src is a still image, is missing or cannot be read (logged). The GIF is
    written again on every call, so it follows changes to the conversion.
    """
    if not src.is_file():
        return None
    try:
        with Image.open(src) as image:
            if getattr(image, "n_frames", 1) < 2:
                return None
            frames, durations = [], []
            for frame in ImageSequence.Iterator(image):
                # Loading the frame sets its duration.
                frames.append(flatten(frame, background))
                durations.append(frame.info.get("duration", 100))
            loop = image.info.get("loop", 0)
    except (OSError, UnidentifiedImageError) as exc:
        logger.warning("Could not read %s, kept it as is: %s", src, exc)
        return None

    # One palette for all frames, so their colors don't shift: quantize the frames
    # together, stacked. It is exact for images of up to MAX_COLORS colors.
    width, height = frames[0][0].size
    stack = Image.new("RGB", (width, height * len(frames)))
    for number, (rgb, _) in enumerate(frames):
        stack.paste(rgb, (0, number * height))
    stack = stack.quantize(MAX_COLORS, dither=Image.Dither.NONE)
    palette = stack.getpalette()[: MAX_COLORS * 3]
    palette += [0, 0, 0] * (256 - len(palette) // 3)

    gif_frames = []
    for number, (_, transparent) in enumerate(frames):
        gif_frame = stack.crop((0, number * height, width, (number + 1) * height))
        gif_frame.paste(TRANSPARENT_INDEX, mask=transparent)
        gif_frame.putpalette(palette)
        gif_frames.append(gif_frame)

    dest = src.with_suffix(".gif")
    gif_frames[0].save(
        dest,
        save_all=True,
        append_images=gif_frames[1:],
        duration=gif_durations(durations),
        loop=loop,
        # Clear each frame before the next, so that transparent pixels show no trace of it.
        disposal=2,
        transparency=TRANSPARENT_INDEX,
        optimize=False,
    )
    return dest
