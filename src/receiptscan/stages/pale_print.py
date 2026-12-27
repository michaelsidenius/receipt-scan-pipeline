"""Draws print again that is so pale that ``tone`` took it for paper; the rest of the page stays as it is.

Thermal paper fades unevenly: in one line, a word can be black and the next one hardly darker than
the paper. A limit between print and paper that keeps such a word would keep creases, stains and
grain on every other page, too. Therefore

* only pages are drawn again whose print is pale for the most part; all others are not touched
* there, only marks count that are as big as a letter: grain and specks are smaller, most creases longer
* and only where the paper is clean: on a stained or grey area most marks are specks.

How dark the strokes are is measured in every place, and that tone becomes black. Nothing on the
page is made lighter, and creases as big as a letter become darker with the print.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

from ..images import Floats, average_where, shrink, to_pixels
from ..model import MM_PER_INCH, PAPER_LEVEL, Mask, Pixels, Sheet
from ..settings import option
from . import Context
from .clarify import solid_strokes


@dataclass(frozen=True)
class Settings:
    """Drawing very pale print again."""

    pale_from: float = option(0.5, "Strokes from this tone on (0-1) are pale.", minimum=0, maximum=1)
    palest: float = option(0.86, "A mark that is nowhere darker than this (0-1) is not print.", minimum=0, maximum=1)
    faded_page: float = option(
        0.4, "A page is drawn again only if at least this part of its print is pale, 0-1.", minimum=0, maximum=1
    )
    share: float = option(0.2, "This part of the print nearby must be pale, 0-1.", minimum=0, maximum=1)
    area_mm: float = option(8.0, "How big an area is judged.", minimum=0.5, maximum=100)
    clean_paper: float = option(
        0.7, "Paper darker than this part (0-1) of the tone of clean paper is stained or tinted.", minimum=0, maximum=1
    )
    smallest_mm2: float = option(0.25, "Smaller marks are specks.", minimum=0, maximum=100)
    longest_mm: float = option(8.0, "Longer marks are creases or shadows, if they are not level lines.", minimum=1)
    specks: float = option(
        0.25, "Where specks make up more than this part of all marks (0-1), the paper is not clean.", minimum=0, maximum=1
    )
    blur_mm: float = option(0.06, "Blur that closes gaps in the strokes.", minimum=0, maximum=1)
    thicken_mm: float = option(0.127, "Strokes grow by this on every side.", minimum=0, maximum=1)
    white: float = option(0.93, "This tone becomes white.", minimum=0.01, maximum=1)


EDGE = 0.92
"""A mark reaches as far as the page is darker than this."""
DARKEST_BLACK = 0.4
PALEST_BLACK = 0.8
"""The tone that becomes black follows the strokes between these two. Above, grain would become black."""
STROKE_MM = 1.5
"""The tone of the strokes is an average over an area of this size: one or two letters."""
LINE_MM = 0.8
"""A level mark that is not higher than this is a printed line, however long it is."""
RAMP = 0.15
"""Shares have no sharp limit: the stage fades in over this range."""
SURE_SHARE = 0.35
SURE_DENSITY = 0.08
SURE_PAPER = 0.9
"""To call a whole page faded, only print counts that is no crease, stain or logo shining through: much of
the print around it is pale, it is as dense as in a text (this part of the paper), and the paper is clean.
On a faded page, single words and words on darker paper are drawn again as well."""
LEAST_PRINT_MM2 = 100
"""With less print than this, a few short lines, nobody can tell whether a page is faded."""
DENSITY_RAMP = 0.04
PAPER_RAMP = 0.08
REACH_MM = 0.5
"""Around a letter this much is drawn again, too: dots, and pieces of broken letters."""


def letters_and_specks(tones: Floats, dpi: float, settings: Settings) -> tuple[Mask, Mask]:
    """Marks as big as letters, and marks that are smaller. Those that are too long or too pale are neither."""
    scale = dpi / MM_PER_INCH
    labels, count = ndimage.label(tones < EDGE, structure=np.ones((3, 3)))
    if not count:
        return np.zeros(tones.shape, dtype=np.bool_), np.zeros(tones.shape, dtype=np.bool_)
    size = np.bincount(labels.ravel(), minlength=count + 1)
    darkest = ndimage.minimum(tones, labels, np.arange(count + 1))
    boxes = ndimage.find_objects(labels)
    height, width = (np.array([0, *(box[axis].stop - box[axis].start for box in boxes)]) / scale for axis in (0, 1))
    small = size < settings.smallest_mm2 * scale**2
    too_long = (np.maximum(height, width) > settings.longest_mm) & (height > LINE_MM)
    letters = ~small & ~too_long & (darkest < settings.palest)
    letters[0] = small[0] = False
    return letters[labels], small[labels]


def _above(values: Floats, limit: float, ramp: float) -> Floats:
    """0 well below the limit, 1 well above it, 0.5 at the limit."""
    result: Floats = np.clip((values - limit) / ramp + 0.5, 0, 1)
    return result


def places(tones: Floats, paper: Floats, dpi: float, settings: Settings) -> tuple[Floats, Floats, float]:
    """Where to draw again, 0-1; the tone that becomes black there; and which part of all print is surely pale, 0-1.

    ``paper`` is the tone of the bare paper, 1 = clean. Nothing is drawn if the page as a whole is not faded.
    """
    scale = dpi / MM_PER_INCH
    letters, specks = letters_and_specks(tones, dpi, settings)
    strokes = ndimage.minimum_filter(tones, size=3, mode="nearest")
    spread = settings.area_mm * scale / 2
    pale, amount = average_where((strokes > settings.pale_from).astype(np.float32), letters, spread)
    dirt, _ = average_where(specks.astype(np.float32), letters | specks, spread)
    clean = _above(-dirt, -settings.specks, RAMP)

    surely = (
        _above(pale, SURE_SHARE, RAMP) * _above(amount, SURE_DENSITY, DENSITY_RAMP) * _above(paper, SURE_PAPER, PAPER_RAMP)
    )
    printed = np.count_nonzero(letters)
    faded = float((surely * clean)[letters].sum()) / max(1, printed)
    if faded < settings.faded_page or printed < LEAST_PRINT_MM2 * scale**2:
        return np.zeros_like(tones), np.ones_like(tones), faded

    weight = clean * _above(pale, settings.share, RAMP) * _above(paper, settings.clean_paper, PAPER_RAMP)
    weight *= np.clip(2 - ndimage.distance_transform_edt(~letters) / scale / REACH_MM, 0, 1)
    black, _ = average_where(strokes, letters, STROKE_MM * scale / 2)
    return weight.astype(np.float32), np.clip(black, DARKEST_BLACK, PALEST_BLACK).astype(np.float32), faded


def draw(evened: Pixels, weight: Floats, black: Floats, dpi: int, settings: Settings) -> Floats:
    """The pale print as dark strokes on white, 0-1; white where ``weight`` is 0."""
    height, width = evened.shape[:2]
    weight, black = (np.asarray(Image.fromarray(part).resize((width, height), Image.BILINEAR)) for part in (weight, black))
    strokes = solid_strokes(evened, dpi, settings.blur_mm, settings.thicken_mm)
    drawn = np.clip((strokes - black) / np.maximum(0.01, settings.white - black), 0, 1)
    result: Floats = 1 - weight * (1 - drawn)
    return result


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    for side in sheet.kept():
        if side.evened is None:
            continue
        # Half the resolution is enough to find letters, and takes a quarter of the time.
        tones = ndimage.gaussian_filter(shrink(side.evened.image, 2).min(2).astype(np.float32) / 255, 0.5)
        paper = shrink(side.evened.paper, 2).min(2).astype(np.float32) / PAPER_LEVEL
        weight, black, faded = places(tones, paper, sheet.dpi / 2, settings)
        side.notes["pale_percent"] = round(100 * faded)
        if weight.any():
            drawn = draw(side.evened.image, weight, black, sheet.dpi, settings)
            side.image = np.minimum(side.image, to_pixels(drawn)[:, :, None])
