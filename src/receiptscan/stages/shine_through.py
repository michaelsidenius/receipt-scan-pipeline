"""Removes print from the other side that shines through thin paper.

Both sides are scanned, so the other side is known for every pixel, and its effect can be
divided out::

    seen = own print x (1 - strength x darkness of the other side, slightly blurred)

The strength depends on the paper. It is measured where the other side has solid print and
this side has none. Needs the stage ``paper`` before it, which lines up the two sides.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from ..images import Floats, to_pixels
from ..model import PAPER_LEVEL, Sheet, Side
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Removing print that shines through from the other side."""

    blur_mm: float = option(0.21, "How much the light spreads in the paper.", minimum=0, maximum=2)
    default_strength: float = option(
        0.18, "Used if the other side has too little solid print to measure it.", minimum=0, maximum=0.9
    )
    max_strength: float = option(0.45, "More than this is not shine-through.", minimum=0, maximum=0.9)
    measure_area_mm2: float = option(11.5, "Solid print needed on the other side to measure the strength.", minimum=0)


def _darkness(side: Side, blur: float) -> Floats:
    """How dark the print is, 0 (paper) to 1, seen from the other side."""
    tone = side.image[:, ::-1].astype(np.float32) / PAPER_LEVEL
    assert side.outside is not None
    tone[side.outside[:, ::-1]] = 1
    if blur > 0:
        tone = ndimage.gaussian_filter(tone, (blur, blur, 0), mode="nearest", truncate=3)
    # The lightest tenth is not print but shading of the paper.
    result: Floats = np.clip((0.9 - tone) / 0.9, 0, 1)
    return result


def measure_strength(own: Side, dark: Floats, needed: float) -> float | None:
    """How much of the other side comes through: the median over its solid areas. None = too few."""
    assert own.outside is not None
    tone = own.image[::2, ::2].mean(2, dtype=np.float32) / PAPER_LEVEL
    solid = (dark[::2, ::2].max(2) > 0.6) & (tone > 0.5) & ~own.outside[::2, ::2]
    if solid.sum() * 4 < needed:
        return None
    return float(np.median((1 - tone[solid]) / dark[::2, ::2].max(2)[solid]))


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    if len(sheet.sides) != 2 or any(side.outside is None for side in sheet.sides):
        return
    if sheet.sides[0].image.shape != sheet.sides[1].image.shape:
        return
    blur = settings.blur_mm * sheet.dpi / 25.4
    seen = [_darkness(side, blur) for side in sheet.sides]
    needed = settings.measure_area_mm2 / sheet.mm2(1)
    for own, dark in zip(sheet.sides, reversed(seen)):
        measured = measure_strength(own, dark, needed)
        strength = settings.default_strength if measured is None else measured
        strength = min(max(strength, 0.0), settings.max_strength)
        own.notes["shine_through"] = round(strength, 2) if measured is not None else f"{strength:.2f} (default)"
        own.image = to_pixels(own.image.astype(np.float32) / 255 / (1 - strength * dark))
