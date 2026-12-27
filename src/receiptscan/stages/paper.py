"""Finds the paper in the scan, lines up its two sides, and evens out the brightness.

For scanners that show a background around the paper that differs from it. Afterwards

* both images show the same rectangle of paper, the second one mirrored, so that a place on
  one side is found on the other by turning the row around;
* bare paper has the level ``PAPER_LEVEL`` in all three colours;
* ``side.outside`` tells where there is no paper, the shadow along its edge included.
"""

from __future__ import annotations

from dataclasses import dataclass
from operator import itemgetter

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from ..images import Floats, enlarge, shrink
from ..model import PAPER_LEVEL, Mask, Pixels, Sheet, Side
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Finding the paper, lining up both sides."""

    background: float = option(0.745, "Tone of the scan where there is no paper, 0-1.", minimum=0, maximum=1)
    contrast: float = option(0.03, "Paper differs from the background by at least this much.", minimum=0.005, maximum=0.5)
    sensor_offset_mm: float = option(
        4.83, "The first side is read this much later than the second (negative: earlier).", minimum=-100, maximum=100
    )
    shadow_side_mm: float = option(2.0, "Width of the shadow along the long edges of the paper.", minimum=0, maximum=20)
    shadow_end_mm: float = option(1.7, "Width of the shadow at the upper and lower edge.", minimum=0, maximum=20)


WORK_DPI = 75
"""Resolution for finding the edges; enough, and quick."""
SMOOTH_ROWS = 41
"""Rows or columns averaged for the position of an edge: dents and curled corners are smoothed over."""
MIN_PAPER = 60
"""Fewer rows or columns with paper (at WORK_DPI) than this are not a sheet of paper."""


def _running_median(values: NDArray[np.intp]) -> NDArray[np.intp]:
    result: NDArray[np.intp] = ndimage.median_filter(values, size=SMOOTH_ROWS, mode="nearest")
    return result


def _paper_mask(small: Floats, background: float, contrast: float) -> Mask:
    """True where the image differs from the background around the paper."""
    margin = max(4, small.shape[1] // 40)
    around = np.median(np.concatenate([small[:, :margin], small[:, -margin:]], axis=1), axis=1)
    # Only what looks like the background is one: wide paper covers the margins.
    covered = np.abs(around - background).max(1) > contrast
    around[covered] = background
    differs = np.abs(small - around[:, None]).max(2) > contrast
    result: Mask = ndimage.median_filter(differs, size=5)
    return result


def find_outside(image: Pixels, dpi: int, settings: Settings) -> tuple[Mask, int] | None:
    """Where there is no paper, at a lower resolution, and the factor to it. None = no paper found."""
    factor = max(1, round(dpi / WORK_DPI))
    paper = _paper_mask(shrink(image, factor).astype(np.float32) / 255, settings.background, settings.contrast)
    outside = np.zeros_like(paper)
    scale = dpi / factor / 25.4
    # Rows first, then columns: in each, the paper lies between the first and the last mark.
    for mask, out, shadow_mm in ((paper, outside, settings.shadow_side_mm), (paper.T, outside.T, settings.shadow_end_mm)):
        shadow, length = round(shadow_mm * scale), mask.shape[1]
        used = mask.sum(1) >= 8
        lines = np.flatnonzero(used)
        if len(lines) < MIN_PAPER:
            return None
        first = _running_median(mask[lines].argmax(1))
        last = _running_median(length - 1 - mask[lines][:, ::-1].argmax(1))
        # An edge at the border of the scan has no shadow.
        first = np.where(first > 1, first + shadow, 0)
        last = np.where(last < length - 2, last - shadow, length - 1)
        position = np.arange(length)
        out[lines] |= (position < first[:, None]) | (position > last[:, None])
        out[~used] = True
    return outside, factor


def _shifted(array: NDArray[np.generic], rows: int, fill: int | bool) -> NDArray[np.generic]:
    """Moved down by some rows (negative: up); what comes in is filled."""
    if not rows:
        return array
    moved = np.full_like(array, fill)
    if rows > 0:
        moved[rows:] = array[:-rows]
    else:
        moved[:rows] = array[-rows:]
    return moved


def even_brightness(side: Side) -> None:
    """Brings bare paper to PAPER_LEVEL, each colour by itself, so a tint goes too."""
    assert side.outside is not None
    inside = side.image[::4, ::4][~side.outside[::4, ::4]]
    if not len(inside):
        return
    tone = np.maximum(np.percentile(inside, 90, axis=0), 60)
    side.notes["paper_tone"] = [round(float(value)) for value in tone]
    table = np.clip(np.arange(256)[:, None] * (PAPER_LEVEL / tone) + 0.5, 0, 255).astype(np.uint8)
    side.image = np.stack([table[side.image[:, :, colour], colour] for colour in range(3)], axis=2)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    masks: list[Mask] = []
    for side in sheet.sides:
        found = find_outside(side.image, sheet.dpi, settings)
        side.notes["paper_found"] = found is not None
        height, width = side.image.shape[:2]
        masks.append(np.zeros((height, width), bool) if found is None else enlarge(*found, (height, width)))

    if len(sheet.sides) == 2 and sheet.sides[0].image.shape == sheet.sides[1].image.shape:
        # Bring the second side to the rows of the first.
        rows = round(settings.sensor_offset_mm * sheet.dpi / 25.4)
        second = sheet.sides[1]
        second.reshape(lambda image: _shifted(image, rows, round(settings.background * 255)).astype(np.uint8))
        masks[1] = _shifted(masks[1], rows, True).astype(bool)
        inside = ~masks[0] | ~masks[1][:, ::-1]
        box = _box(inside)
        if box:
            mirrored = box[0], slice(inside.shape[1] - box[1].stop, inside.shape[1] - box[1].start)
            for side, mask, cut in zip(sheet.sides, masks, (box, mirrored)):
                side.reshape(itemgetter(cut))
                side.outside = mask[cut]
    else:
        for side, mask in zip(sheet.sides, masks):
            single = _box(~mask)
            if single:
                side.reshape(itemgetter(single))
                side.outside = mask[single]

    for side, mask in zip(sheet.sides, masks):
        if side.outside is None:
            side.outside = mask
        even_brightness(side)


def _box(inside: Mask) -> tuple[slice, slice] | None:
    rows, columns = np.flatnonzero(inside.any(1)), np.flatnonzero(inside.any(0))
    if not len(rows):
        return None
    return slice(int(rows[0]), int(rows[-1]) + 1), slice(int(columns[0]), int(columns[-1]) + 1)
