"""Turns pages that were pulled in at an angle, so that the lines of text are level.

At the right angle, rows of text and rows of white between them give the sharpest change of
dark and light from the top of the page to the bottom.

Both sides of a sheet are the same piece of paper, so they are askew by the same angle, one to the left and one to
the right. A back with slanted advertisements says something else; then the side with the clearer lines is believed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial

import numpy as np
from numpy.typing import NDArray

from ..images import gray, rotate, shrink
from ..model import Pixels, Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Making the lines of text level."""

    max_degrees: float = option(25.0, "Largest angle to look for, both ways.", minimum=0, maximum=45)
    min_degrees: float = option(0.3, "Pages that are straighter than this are left alone.", minimum=0, maximum=45)
    print_below: float = option(0.7, "What is darker than this (0-1) counts as print.", minimum=0, maximum=1)
    disagree_degrees: float = option(
        5.0,
        "If the angles of the two sides of a sheet differ by more than this, the side with clearer lines counts for both.",
        minimum=0,
        maximum=90,
    )


@dataclass(frozen=True)
class Slope:
    """How the text of a page lies."""

    degrees: float
    """The page must be turned clockwise by this to be level."""
    clearness: float
    """How much better the lines are at this angle than at others; 1 = no better, 0 = too little print to say."""


WORK_DPI = 75
COARSE = 1.0
"""Degrees between the angles that are tried first."""
MIN_POINTS = 200


def _sharpness(rows: NDArray[np.float64], columns: NDArray[np.float64], degrees: float) -> float:
    """How much the number of marks changes from row to row when the page is turned by this angle."""
    angle = np.deg2rad(degrees)
    turned = rows * np.cos(angle) + columns * np.sin(angle)
    turned -= turned.min()
    lines = np.bincount(turned.astype(np.intp))
    return float(np.sum(np.square(lines, dtype=np.float64)))


def find_slope(image: Pixels, dpi: int, settings: Settings) -> Slope:
    """The angle at which the text of a page is level."""
    small = gray(shrink(image, max(1, round(dpi / WORK_DPI))))
    rows, columns = (points.astype(np.float64) for points in np.nonzero(small < settings.print_below))
    if len(rows) < MIN_POINTS:
        return Slope(0.0, 0.0)
    best, usual = 0.0, 0.0
    # Whole degrees over the full range, then finer around the best one.
    reach = settings.max_degrees
    for step in (COARSE, 0.2, 0.05):
        count = round(reach / step)
        angles = [best + step * number for number in range(-count, count + 1)]
        angles = [angle for angle in angles if abs(angle) <= settings.max_degrees]
        found = [_sharpness(rows, columns, angle) for angle in angles]
        best = angles[int(np.argmax(found))]
        usual = usual or float(np.median(found))
        if step == COARSE and count and abs(best) > settings.max_degrees - COARSE:
            # Best at the end of the range means that it goes on getting better: no lines of text, or upright ones.
            return Slope(0.0, 0.0)
        reach = step
    return Slope(best, max(found) / usual)


def agreed(slopes: Sequence[Slope], settings: Settings) -> list[float]:
    """The angle for each side of one sheet."""
    angles = [slope.degrees for slope in slopes]
    # On the back the same slant goes the other way, so the two angles of a sheet make zero.
    if len(slopes) == 2 and abs(sum(angles)) > settings.disagree_degrees:
        if slopes[0].clearness >= slopes[1].clearness:
            return [angles[0], -angles[0]]
        return [-angles[1], angles[1]]
    return angles


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    sides = sheet.kept()
    slopes = [find_slope(side.image, sheet.dpi, settings) for side in sides]
    for side, angle in zip(sides, agreed(slopes, settings)):
        side.notes["angle"] = round(angle, 2)
        if abs(angle) >= settings.min_degrees:
            side.reshape(partial(rotate, degrees=angle))
            side.outside = None
