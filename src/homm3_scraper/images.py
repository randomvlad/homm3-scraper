"""Prepare downloaded images for the Alfred workflow: set PNG resolution to 72 DPI, convert
animated WebP images to GIF, which the workflow shows animated (it shows WebP as a still
image), and merge an image with its background."""

import itertools
import logging
import struct
import zlib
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

# Resolution of the images. macOS draws an image at its pixel size scaled by 72 / DPI, so
# a higher DPI makes it look smaller in Alfred.
DPI = 72

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# pHYs chunk body: pixels per meter on x and y, then unit 1 (meter).
PNG_PHYS = struct.pack(">IIB", *[round(DPI / 0.0254)] * 2, 1)
# EXIF can hold a resolution of its own, which macOS also reads.
PNG_DROPPED_CHUNKS = {b"pHYs", b"eXIf"}

logger = logging.getLogger(__name__)


def png_chunk(chunk_type: bytes, body: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + body)
    return struct.pack(">I", len(body)) + chunk_type + body + struct.pack(">I", crc)


def set_dpi(path: Path):
    """Set a PNG image's resolution to DPI, removing its EXIF, and rewrite the file if that
    changes it. The image data is kept byte for byte.

    Other formats are left as is: the wiki's WebP and GIF images carry no resolution, so
    they show at 72 DPI already. A missing or malformed PNG is left as is (logged).
    """
    if path.suffix.lower() != ".png" or not path.is_file():
        return
    data = path.read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        logger.warning("Not a PNG, kept its DPI as is: %s", path)
        return

    chunks = []
    offset = len(PNG_SIGNATURE)
    while offset < len(data):
        if offset + 8 > len(data):
            logger.warning("Truncated PNG, kept its DPI as is: %s", path)
            return
        length, chunk_type = struct.unpack(">I4s", data[offset : offset + 8])
        end = offset + 12 + length
        if end > len(data):
            logger.warning("Truncated PNG, kept its DPI as is: %s", path)
            return
        chunks.append((chunk_type, data[offset:end]))
        offset = end
    if not chunks or chunks[0][0] != b"IHDR":
        logger.warning("PNG does not start with IHDR, kept its DPI as is: %s", path)
        return

    # pHYs must come before the image data: put it right after the IHDR header.
    rewritten = PNG_SIGNATURE + chunks[0][1] + png_chunk(b"pHYs", PNG_PHYS)
    rewritten += b"".join(
        raw for chunk_type, raw in chunks[1:] if chunk_type not in PNG_DROPPED_CHUNKS
    )
    if rewritten != data:
        path.write_bytes(rewritten)


def merge_images(background: Path, foreground: Path, dest: Path) -> bool:
    """Write the foreground drawn over the background to dest, as a PNG of the background's
    size. Return False if either is missing or cannot be read (logged).

    The foreground is centered and aligned to the bottom, as on the wiki's creature cards:
    a few portraits are taller than their background, and lose what sticks out at the top.
    """
    try:
        with Image.open(background) as image:
            merged = image.convert("RGBA")
        with Image.open(foreground) as image:
            layer = Image.new("RGBA", merged.size)
            # Unlike alpha_composite(), paste() takes an offset outside of the image.
            layer.paste(
                image.convert("RGBA"),
                ((merged.width - image.width) // 2, merged.height - image.height),
            )
    except (OSError, UnidentifiedImageError) as exc:
        logger.warning("Could not merge %s with %s: %s", foreground, background, exc)
        return False
    merged.alpha_composite(layer)
    merged.save(dest, optimize=True)
    set_dpi(dest)
    return True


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
