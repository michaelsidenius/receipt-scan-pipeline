"""Leaves out sides without print.

An empty back is seldom quite clean: a crease, a tear or the shadow of the paper's edge leaves a dark
line. Such a line is one long thin mark, while print and writing are many marks or have some height.
So long thin marks do not count.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from ..images import gray
from ..model import Mask, Sheet
from ..settings import option
from . import Context

Numbers = NDArray[np.float64]


@dataclass(frozen=True)
class Settings:
    """Leaving out empty sides."""

    ink_mm2: float = option(5.0, "A side with less print than this is empty.", minimum=0)
    ink_below: float = option(0.55, "Print is darker than this (0-1).", minimum=0, maximum=1)
    line_length_mm: float = option(
        5.0, "A mark of at least this length is no print but a crease, a tear or the edge of the paper,", minimum=0
    )
    line_width_mm: float = option(1.5, "if it fits into a strip of this width. 0 = all marks count.", minimum=0)


def in_lines(ink: Mask, length: float, width: float) -> int:
    """How many pixels of ink belong to marks that are at least so long and at most so wide, in pixels.

    The size of a mark is that of the rectangle with the same spread, in whatever direction it lies.
    """
    labels, count = ndimage.label(ink, structure=np.ones((3, 3)))
    if not count or not width:
        return 0
    rows, columns = (place.astype(np.float64) for place in np.nonzero(ink))
    mark = labels[ink]
    size = np.bincount(mark, minlength=count + 1).astype(float)
    size[0] = 1  # no ink there, only to divide by

    def mean(values: Numbers) -> Numbers:
        result: Numbers = np.bincount(mark, weights=values, minlength=count + 1) / size
        return result

    y, x = rows - mean(rows)[mark], columns - mean(columns)[mark]
    down, across, both = mean(y * y), mean(x * x), mean(x * y)
    middle, reach = (down + across) / 2, np.hypot((down - across) / 2, both)
    # A rectangle's side is the root of twelve times its variance.
    longest, narrowest = np.sqrt(12 * (middle + reach)), np.sqrt(12 * np.maximum(middle - reach, 0))
    lines = (longest >= length) & (narrowest <= width)
    lines[0] = False
    return int(size[lines].sum())


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """If all sides are empty, the one with most print stays: paper went through, so something is delivered."""
    areas = []
    for side in sheet.kept():
        ink = gray(side.image) < settings.ink_below
        area = sheet.mm2(int(np.count_nonzero(ink)))
        side.notes["ink_mm2"] = round(area, 2)
        if area >= settings.ink_mm2:
            lines = sheet.mm2(in_lines(ink, sheet.px(settings.line_length_mm), settings.line_width_mm * sheet.dpi / 25.4))
            side.notes["lines_mm2"] = round(lines, 2)
            area -= lines
        areas.append((area, side))
    if not areas:
        return
    most = max(areas, key=lambda item: item[0])[1]
    for area, side in areas:
        if area < settings.ink_mm2 and side is not most:
            side.dropped = f"empty ({area:.1f} mm2 of print)"
