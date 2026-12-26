"""What the stages work on: sheets, their sides, and words read on them."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

Pixels = NDArray[np.uint8]
"""An image: rows x columns x 3 (red, green, blue), 0 = black, 255 = full white."""

Mask = NDArray[np.bool_]
"""One true or false per pixel."""

PAPER_LEVEL = 230
"""Level of bare paper after the stage ``paper``. The room above it keeps pale print on
paper that is a little brighter in some places."""

MM_PER_INCH = 25.4


@dataclass(frozen=True)
class Word:
    """One word found by text recognition."""

    text: str
    confidence: float
    """0-100."""


@dataclass
class Side:
    """One side of a sheet."""

    name: str
    """For messages, for example ``sheet 1 side 2``."""
    image: Pixels
    outside: Mask | None = None
    """True where there is no paper. Set by the stage ``paper``; None = unknown."""
    words: list[Word] = field(default_factory=list)
    """Set by the stage ``orientation``, for the image in its final position."""
    dropped: str = ""
    """Why this side is left out of the PDF; empty = it is not."""
    notes: dict[str, object] = field(default_factory=dict)
    """What the stages measured and did, for the log and for tests."""


@dataclass
class Sheet:
    """A piece of paper: one or two sides, in the order they will have in the PDF."""

    number: int
    sides: list[Side]
    dpi: int

    def px(self, millimetres: float) -> int:
        """Millimetres in whole pixels, at least 1."""
        return max(1, round(millimetres * self.dpi / MM_PER_INCH))

    def mm2(self, pixels: float) -> float:
        """A number of pixels as an area in square millimetres."""
        return pixels * (MM_PER_INCH / self.dpi) ** 2

    def kept(self) -> list[Side]:
        """The sides that go into the PDF."""
        return [side for side in self.sides if not side.dropped]
