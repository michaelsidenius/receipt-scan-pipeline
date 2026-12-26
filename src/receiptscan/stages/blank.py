"""Leaves out sides without print."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..images import gray
from ..model import Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Leaving out empty sides."""

    ink_mm2: float = option(5.0, "A side with less print than this is empty.", minimum=0)
    ink_below: float = option(0.55, "Print is darker than this (0-1).", minimum=0, maximum=1)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """If all sides are empty, the one with most print stays: paper went through, so something is delivered."""
    areas = []
    for side in sheet.kept():
        area = sheet.mm2(int(np.count_nonzero(gray(side.image) < settings.ink_below)))
        side.notes["ink_mm2"] = round(area, 2)
        areas.append((area, side))
    if not areas:
        return
    most = max(areas, key=lambda item: item[0])[1]
    for area, side in areas:
        if area < settings.ink_mm2 and side is not most:
            side.dropped = f"empty ({area:.1f} mm2 of print)"
