# /// script
# requires-python = ">=3.14"
# dependencies = ["numpy", "pillow", "scipy"]
# ///
"""Convert map editor screenshots of creatures on snow into adventure map images like the
wiki's: the creature on a transparent background, with its shadow in translucent black.

Reads assets/creatures/screenshots/*.png, named e.g. "bulwark-lvl1+-kobold-foreman.png", and
writes e.g. assets/creatures/Kobold_Foreman_(adventure_map).webp.

    uv run scripts/convert_creature_screenshots.py

How a pixel is classified:
- Background: snow (bright, nearly neutral) connected to the border of the screenshot.
- Shadow: the game draws it by darkening the terrain in 15-bit color, to exactly 1/2 of
  the snow color, or 3/4 at its edge. So it is a color that the snow around the creature
  would have under the shadow, in a group of pixels that touches the background or is too
  big to be a few creature pixels that happen to have that color.
- Background too: snow seen through a gap in the creature, framed by its dark outline, or
  enclosed by its shadow. Bright pixels framed by lighter ones, such as white fur, and
  single pixels, such as the glint of an eye, are the creature's.
- Creature: everything else.
"""

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT_DIR = ROOT / "assets" / "creatures" / "screenshots"
OUTPUT_DIR = ROOT / "assets" / "creatures"

# The name of a screenshot without its town and level, e.g. "kobold-foreman".
FILE_NAME = re.compile(r"^[a-z]+-lvl\d\+*-?(?P<name>.+)\.png$")

# Alpha of the shadow and of its edge, as in the wiki images.
SHADOW_ALPHA = 191
SHADOW_EDGE_ALPHA = 127
# Most a shadow pixel may differ, per channel, from the computed color.
TOLERANCE = 2
# Groups of shadow colored pixels at least this big are shadow, even when the creature
# encloses them.
MIN_ENCLOSED_SHADOW = 3
# Snow colored groups at least this big, framed by pixels darker than this (median
# lightness), are snow seen through a gap in the creature.
MIN_GAP = 3
MAX_GAP_FRAME_LIGHTNESS = 120

EIGHT_NEIGHBORS = np.ones((3, 3), bool)


def creature_name(path: Path) -> str:
    """E.g. "bulwark-lvl4+yeti-runemaster.png" -> "Yeti Runemaster"."""
    match = FILE_NAME.match(path.name)
    if not match:
        raise ValueError(f"unexpected file name {path.name}")
    return " ".join(word.capitalize() for word in match["name"].split("-"))


def unscale(pixels: np.ndarray) -> np.ndarray:
    """Undo the 2x scaling of a Retina screenshot: find the offset of the grid of 2x2
    pixel blocks and keep one pixel of each. Return the pixels as they are if unscaled."""
    for dy in range(2):
        for dx in range(2):
            height = (pixels.shape[0] - dy) // 2 * 2
            width = (pixels.shape[1] - dx) // 2 * 2
            grid = pixels[dy : dy + height, dx : dx + width]
            blocks = grid.reshape(height // 2, 2, width // 2, 2, 3)
            if (blocks == blocks[:, :1, :, :1]).all():
                return grid[::2, ::2]
    return pixels


def touching(labels: np.ndarray, count: int, mask: np.ndarray) -> list[int]:
    """The labels of the groups that touch the mask."""
    near = ndimage.binary_dilation(mask, EIGHT_NEIGHBORS)
    return [label for label in range(1, count + 1) if (near & (labels == label)).any()]


def gaps(labels: np.ndarray, count: int, lightness: np.ndarray) -> list[int]:
    """The labels of the groups that are big enough and framed by dark pixels."""
    found = []
    for label in range(1, count + 1):
        group = labels == label
        frame = ndimage.binary_dilation(group, EIGHT_NEIGHBORS) & ~group
        if group.sum() >= MIN_GAP and np.median(lightness[frame]) < MAX_GAP_FRAME_LIGHTNESS:
            found.append(label)
    return found


def shaded(colors: np.ndarray, factor: float) -> np.ndarray:
    """Darken 24-bit colors the way the game does, in 5 bits per channel."""
    channels = (colors >> 3) * int(factor * 4) // 4
    return (channels << 3) | (channels >> 2)


def has_color(pixels: np.ndarray, colors: np.ndarray) -> np.ndarray:
    difference = np.abs(pixels[:, :, None, :] - colors[None, None, :, :])
    return (difference <= TOLERANCE).all(-1).any(-1)


def cut_out(pixels: np.ndarray) -> np.ndarray:
    """Return the RGBA image of the creature and its shadow."""
    pixels = pixels.astype(int)
    red, blue = pixels[..., 0], pixels[..., 2]
    lightness = pixels.mean(-1)
    chroma = pixels.max(-1) - pixels.min(-1)

    snow = (lightness >= 205) & (chroma <= 40)
    labels, _ = ndimage.label(snow, EIGHT_NEIGHBORS)
    edges = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    background = np.isin(labels, list(set(edges) - {0}))

    # The colors of the snow, which is nearly neutral or bluish. Distinctly warm whites
    # are left out: they can be highlights of the creature that touch the background.
    snow_colors = np.unique(pixels[background & ((chroma <= 10) | (blue >= red))], axis=0)
    full = has_color(pixels, np.unique(shaded(snow_colors, 1 / 2), axis=0))
    edge = has_color(pixels, np.unique(shaded(snow_colors, 3 / 4), axis=0)) & ~full

    labels, count = ndimage.label((full | edge) & ~background, EIGHT_NEIGHBORS)
    big = [label for label in range(1, count + 1) if (labels == label).sum() >= MIN_ENCLOSED_SHADOW]
    shadow = np.isin(labels, touching(labels, count, background) + big)

    # Snow seen through gaps in the creature, or enclosed by its shadow, is background too
    # (but not the creature's cream highlights next to the shadow).
    labels, count = ndimage.label(snow & ~background, EIGHT_NEIGHBORS)
    near_shadow = np.isin(labels, touching(labels, count, shadow)) & (chroma <= 20)
    background |= np.isin(labels, gaps(labels, count, lightness)) | near_shadow

    creature = ~background & ~shadow
    image = np.zeros((*pixels.shape[:2], 4), np.uint8)
    image[creature, :3] = pixels[creature]
    image[creature, 3] = 255
    image[shadow & full, 3] = SHADOW_ALPHA
    image[shadow & edge, 3] = SHADOW_EDGE_ALPHA

    rows, columns = np.nonzero(image[..., 3])
    if rows.size == 0:
        raise ValueError("no creature found")
    return image[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]


def main() -> int:
    screenshots = sorted(SCREENSHOT_DIR.glob("*.png"))
    if not screenshots:
        print(f"No screenshots found in {SCREENSHOT_DIR}", file=sys.stderr)
        return 1

    failed = 0
    for screenshot in screenshots:
        try:
            name = creature_name(screenshot)
            pixels = unscale(np.array(Image.open(screenshot).convert("RGB")))
            image = Image.fromarray(cut_out(pixels))
        except ValueError as exc:
            print(f"Skipped {screenshot.name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        dest = OUTPUT_DIR / f"{name.replace(' ', '_')}_(adventure_map).webp"
        image.save(dest, lossless=True)
        print(f"{screenshot.name} -> {dest.relative_to(ROOT)} ({image.width}x{image.height})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
