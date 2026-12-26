"""Makes the paper white: outside of it, shading, stains, creases and coloured paper.

The tone of the bare paper is looked for around every spot and divided out. Large printed
areas, for example logos, have no bare paper nearby and are left as they are. Creases are
too narrow for that: they are recognised by being wider and paler than strokes of print, and
evened out in a second pass. After that, tones that are nearly white become white.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

from ..images import Floats, shrink, to_pixels
from ..model import PAPER_LEVEL, Pixels, Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Making the paper white."""

    reach_mm: float = option(3.0, "How far away bare paper is looked for.", minimum=0.5, maximum=20)
    darkest_paper: float = option(0.5, "A lightest tone nearby below this (0-1) is print, not paper.", minimum=0, maximum=1)
    crease_mm: float = option(
        1.5, "Pale marks wider than this are creases or stains, not print. 0 = leave them.", minimum=0, maximum=20
    )
    crease_tone: float = option(0.72, "Marks darker than this (0-1) are print, whatever their width.", minimum=0, maximum=1)
    stain_colour: float = option(
        0.40, "Marks whose colours differ by more than this (0-1) are coloured print, not stains.", minimum=0, maximum=1
    )
    keep_below: float = option(0.66, "Tones darker than this (0-1) are not changed.", minimum=0, maximum=1)
    white_from: float = option(0.86, "Tones from here on (0-1) become white.", minimum=0.01, maximum=1)


WORK_DPI = 37.5
CREASE_DPI = 75
CREASE_RAMP = 0.08
"""Between crease and print there is no sharp limit: over this range of tones the correction fades out."""


def paper_tone(image: Pixels, dpi: int, settings: Settings) -> Floats:
    """The tone of the bare paper around each pixel, 0-1, per colour. 1 inside large print."""
    factor = max(1, round(dpi / WORK_DPI))
    small = shrink(image, factor)
    size = 2 * max(1, round(settings.reach_mm * dpi / 25.4 / factor)) + 1
    light = ndimage.median_filter(small, size=(3, 3, 1), mode="nearest")
    light = ndimage.maximum_filter(light, size=(size, size, 1), mode="nearest")
    tone = ndimage.gaussian_filter(light.astype(np.float32) / 255, (2, 2, 0), mode="nearest")
    tone[tone.min(2) < settings.darkest_paper * PAPER_LEVEL / 255] = PAPER_LEVEL / 255
    return _resize(tone, image)


def crease_tone(image: Pixels, dpi: int, settings: Settings) -> Floats:
    """The tone of creases and stains, 0-1, per colour; 1 where there are none."""
    factor = max(1, round(dpi / CREASE_DPI))
    small = shrink(image, factor)
    size = max(3, round(settings.crease_mm * dpi / 25.4 / factor))
    # Closing: strokes narrower than the window vanish, wider marks stay as they are.
    wide = ndimage.grey_closing(small, size=(size, size, 1), mode="nearest")
    tone = ndimage.gaussian_filter(wide.astype(np.float32) / 255, (1, 1, 0), mode="nearest")
    # Green tells best how dark a mark is: stains are yellowish, so blue makes them look like print.
    paleness = np.clip((tone[:, :, 1:2] - settings.crease_tone) / CREASE_RAMP, 0, 1)
    colour = tone.max(2, keepdims=True) - tone.min(2, keepdims=True)
    paleness *= np.clip((settings.stain_colour - colour) / CREASE_RAMP, 0, 1)
    result: Floats = 1 - paleness * (1 - tone)
    return _resize(result, image)


def _resize(tone: Floats, image: Pixels) -> Floats:
    """Up to the size of the image, smoothly."""
    height, width = image.shape[:2]
    large = [np.asarray(Image.fromarray(tone[:, :, colour]).resize((width, height), Image.BILINEAR)) for colour in range(3)]
    return np.stack(large, axis=2)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    low, high = settings.keep_below, max(settings.white_from, settings.keep_below + 0.01)
    for side in sheet.sides:
        image = side.image
        if side.outside is not None:
            image = image.copy()
            image[side.outside] = PAPER_LEVEL
        values = image.astype(np.float32) / 255 / np.maximum(paper_tone(image, sheet.dpi, settings), 1 / 255)
        if settings.crease_mm:
            values /= np.maximum(crease_tone(to_pixels(values), sheet.dpi, settings), 1 / 255)
        # Only where all three colours are light, so that pure colours stay as they are.
        light = values.min(2) > low
        values[light] = low + (values[light] - low) * ((1 - low) / (high - low))
        side.image = to_pixels(values)
