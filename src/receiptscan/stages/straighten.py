"""Turns pages that were pulled in at an angle, so that the lines of text are level.

At the right angle, rows of text and rows of white between them give the sharpest change of
dark and light from the top of the page to the bottom.
"""

from __future__ import annotations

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


WORK_DPI = 75
MIN_POINTS = 200


def _sharpness(rows: NDArray[np.float64], columns: NDArray[np.float64], degrees: float) -> float:
    """How much the number of marks changes from row to row when the page is turned by this angle."""
    angle = np.deg2rad(degrees)
    turned = rows * np.cos(angle) + columns * np.sin(angle)
    turned -= turned.min()
    lines = np.bincount(turned.astype(np.intp))
    return float(np.sum(np.square(lines, dtype=np.float64)))


def find_angle(image: Pixels, dpi: int, settings: Settings) -> float:
    """Degrees to turn the page clockwise so that its text is level; 0 if there is too little print."""
    small = gray(shrink(image, max(1, round(dpi / WORK_DPI))))
    rows, columns = (points.astype(np.float64) for points in np.nonzero(small < settings.print_below))
    if len(rows) < MIN_POINTS:
        return 0.0
    best = 0.0
    # Whole degrees over the full range, then finer around the best one.
    reach = settings.max_degrees
    for step in (1.0, 0.2, 0.05):
        count = round(reach / step)
        angles = [best + step * number for number in range(-count, count + 1)]
        angles = [angle for angle in angles if abs(angle) <= settings.max_degrees]
        best = max(angles, key=lambda angle: _sharpness(rows, columns, angle))
        reach = step
    return best


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    for side in sheet.kept():
        angle = find_angle(side.image, sheet.dpi, settings)
        side.notes["angle"] = round(angle, 2)
        if abs(angle) >= settings.min_degrees:
            side.reshape(partial(rotate, degrees=angle))
            side.outside = None
