"""Makes the paper white: outside of it, shading, stains, creases and coloured paper.

The tone of the bare paper is looked for around every spot and divided out. Large printed
areas, for example logos, have no bare paper nearby and are left as they are. A field with a
pale tint, as invoices have behind their table, counts as paper and becomes white; the colour
that is weak there is mostly noise and is replaced by what the other colours show. Creases are
too narrow for that: they are recognised by being wider and paler than strokes of print, and
evened out in a second pass. After that, tones that are nearly white become white.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

from ..images import Floats, shrink, to_pixels
from ..model import PAPER_LEVEL, Evened, Pixels, Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Making the paper white."""

    reach_mm: float = option(3.0, "How far away bare paper is looked for.", minimum=0.5, maximum=20)
    darkest_paper: float = option(0.5, "A lightest tone nearby below this (0-1) is print, not paper.", minimum=0, maximum=1)
    darkest_tint: float = option(
        0.35, "The same for the weakest colour of a pale tint, for example blue on yellow paper.", minimum=0, maximum=1
    )
    tint_from: float = option(
        0.12, "A colour weaker than the strongest one by this (0-1) is not trusted on tinted paper.", minimum=0, maximum=1
    )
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
SMOOTH = 1.0
"""Blur of the tone of the paper in pixels at WORK_DPI: steps between two tones become slopes."""
CREASE_DPI = 75
CREASE_RAMP = 0.08
"""Between crease and print there is no sharp limit: over this range of tones the correction fades out."""
PALE = 0.83
"""A tint is pale, and not coloured print, if its strongest colour reaches this part of the level of bare paper."""
TINT_RAMP = 0.12
"""Over this range of tones a weak colour goes from trusted to replaced."""


def paper_tone(image: Pixels, dpi: int, settings: Settings) -> Floats:
    """The tone of the bare paper around each pixel, 0-1, per colour. 1 inside large print."""
    factor = max(1, round(dpi / WORK_DPI))
    small = shrink(image, factor)
    size = 2 * max(1, round(settings.reach_mm * dpi / 25.4 / factor)) + 1
    light = ndimage.median_filter(small, size=(3, 3, 1), mode="nearest")
    # Closing: print vanishes, and a tinted field keeps its exact outline, also beside white paper.
    tone = ndimage.grey_closing(light, size=(size, size, 1), mode="nearest").astype(np.float32) / 255
    level = PAPER_LEVEL / 255
    weakest, strongest = tone.min(2), tone.max(2)
    tinted = (weakest >= settings.darkest_tint * level) & (strongest >= PALE * level)
    tone[(weakest < settings.darkest_paper * level) & ~tinted] = level
    return _resize(ndimage.gaussian_filter(tone, (SMOOTH, SMOOTH, 0), mode="nearest"), image)


def trusted_colours(values: Floats, tone: Floats, settings: Settings) -> Floats:
    """The page with its colours that are weak on tinted paper replaced by the darkest of the others.

    Dividing by a low tone makes the grain of the tint as strong as pale print, and ``clarify`` would darken it.
    Print stays, because it is dark in the other colours too.
    """
    weak = np.clip((tone.max(2, keepdims=True) - tone - settings.tint_from) / TINT_RAMP, 0, 1)
    if not weak.any():
        return values
    # The strongest colour is never weak, so there is always one to take.
    trusted = (values + weak).min(2, keepdims=True)
    result: Floats = values + weak * (trusted - values)
    return result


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
        tone = np.maximum(paper_tone(image, sheet.dpi, settings), 1 / 255)
        values = trusted_colours(image.astype(np.float32) / 255 / tone, tone, settings)
        if settings.crease_mm:
            values /= np.maximum(crease_tone(to_pixels(values), sheet.dpi, settings), 1 / 255)
        side.evened = Evened(to_pixels(values), to_pixels(tone))
        # Only where all three colours are light, so that pure colours stay as they are.
        light = values.min(2) > low
        values[light] = low + (values[light] - low) * ((1 - low) / (high - low))
        side.image = to_pixels(values)
