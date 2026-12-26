"""Paints over the shadow of the paper's edge, for scans where the paper itself cannot be told
from the background (then the stage ``paper`` is of no use).

The shadow is a long thin line at the border of the page. Only marks that are long, thin and
right at the border count, so lines, frames and barcodes inside the receipt stay.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from ..images import disk, enlarge, gray, ink_box, shrink
from ..model import Mask, Pixels, Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Painting over the shadow of the paper's edge."""

    shadow_below: float = option(0.8, "The shadow is darker than this (0-1).", minimum=0, maximum=1)
    min_length: float = option(0.35, "It is at least this part of the page long.", minimum=0.05, maximum=1)
    max_width_mm: float = option(1.7, "And at most this wide.", minimum=0.1, maximum=20)
    border: float = option(0.05, "And within this part of the page from its border.", minimum=0, maximum=0.5)


WORK_DPI = 75
MAX_LEAN = 0.2
"""Paper that was pulled in askew has a leaning edge: this much down per length across."""


def find_shadows(image: Pixels, dpi: int, settings: Settings) -> tuple[Mask, int] | None:
    """The shadows at a lower resolution, and the factor to it. None = there are none."""
    factor = max(1, round(dpi / WORK_DPI))
    dark = gray(shrink(image, factor)) < settings.shadow_below
    dark = ndimage.binary_closing(np.pad(dark, 5), structure=np.ones((3, 9), bool))[5:-5, 5:-5]
    labels, _ = ndimage.label(dark, structure=np.ones((3, 3)))
    height, width = dark.shape
    millimetre = dpi / factor / 25.4
    max_width = settings.max_width_mm * millimetre
    # On an empty side the line is all there is, so distances are not only relative to the page.
    near_rows = max(height * settings.border, 2 * millimetre)
    near_columns = max(width * settings.border, 2 * millimetre)
    chosen = []
    for number, place in enumerate(ndimage.find_objects(labels), start=1):
        rows, columns = place
        tall, wide = rows.stop - rows.start, columns.stop - columns.start
        area = int(np.count_nonzero(labels[place] == number))
        near_end = rows.start <= near_rows or rows.stop >= height - near_rows
        near_side = columns.start <= near_columns or columns.stop >= width - near_columns
        flat = (
            wide >= settings.min_length * width
            and tall <= max(height * 0.08, wide * MAX_LEAN)
            and area / wide <= max_width
            and near_end
        )
        upright = (
            tall >= settings.min_length * height
            and wide <= max(width * 0.08, tall * MAX_LEAN)
            and area / tall <= max_width
            and near_side
        )
        if flat or upright:
            chosen.append(number)
    if not chosen:
        return None
    mask = np.isin(labels, chosen)
    # A logo that touches the line is thicker than the line: it stays.
    thick = ndimage.binary_opening(mask, structure=disk(5))
    mask &= ~ndimage.binary_dilation(thick, structure=disk(6))
    return ndimage.binary_dilation(mask, structure=disk(2)), factor


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    for side in sheet.kept():
        box = ink_box(side.image.min(2) < 0.85 * 255)
        if not box:
            continue
        page = side.image[box].copy()
        found = find_shadows(page, sheet.dpi, settings)
        side.notes["edge_shadow"] = found is not None
        if found is None:
            continue
        page[enlarge(*found, page.shape[:2])] = 255
        side.image = side.image.copy()
        side.image[box] = page
