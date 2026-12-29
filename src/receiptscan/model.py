"""What the stages work on: sheets, their sides, and words read on them."""

from __future__ import annotations

from collections.abc import Callable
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
    left: int = 0
    """Where it stands, in pixels."""
    top: int = 0
    right: int = 0
    bottom: int = 0


@dataclass(frozen=True)
class Evened:
    """A page with its paper evened out, but before nearly white tones became white: very pale print is still there."""

    image: Pixels
    paper: Pixels
    """The tone that the bare paper around each pixel had. PAPER_LEVEL = clean and not tinted."""


@dataclass
class Side:
    """One side of a sheet."""

    name: str
    """For messages, for example ``sheet 1 side 2``."""
    image: Pixels
    """The page as it will be in the PDF. Stages that change its tones replace it."""
    outside: Mask | None = None
    """True where there is no paper. Set by the stage ``paper``; None = unknown."""
    evened: Evened | None = None
    """Set by the stage ``tone``; gone once the page is turned or cut."""
    words: list[Word] = field(default_factory=list)
    """Set by the stage ``orientation``, for the image in its final position."""
    dropped: str = ""
    """Why this side is left out of the PDF; empty = it is not."""
    notes: dict[str, object] = field(default_factory=dict)
    """What the stages measured and did, for the log and for tests."""
    natural: Pixels = field(init=False)
    """The same piece of paper in the same position as ``image``, but with the tones of the scanner.
    Traces of faded print that the cleaning removes are still there, which helps a text reader. The stage ``vanished``
    replaces it on a page that looks blank to everybody."""
    original: Pixels = field(init=False)
    """Like ``natural``, but no stage ever replaces it: what the paper really looks like, for people who want to see it."""

    def __post_init__(self) -> None:
        self.natural = self.original = self.image

    def reshape(self, change: Callable[[Pixels], Pixels]) -> None:
        """Turns, cuts or moves the page: does the same to ``image``, ``natural`` and ``original``.

        ``change`` must depend on the position of pixels only, not on their tones. ``evened`` ends here: no
        later stage needs it. ``outside`` is not
        changed; a stage that has no new one for it sets it to None.
        """
        self.evened = None
        # Often two of them, or all, are one and the same image: that is changed once.
        images = {id(image): image for image in (self.image, self.natural, self.original)}
        changed = {key: change(image) for key, image in images.items()}
        self.image, self.natural, self.original = (changed[id(image)] for image in (self.image, self.natural, self.original))


@dataclass
class Sheet:
    """A piece of paper: one or two sides, in the order they will have in the PDF."""

    number: int
    sides: list[Side]
    dpi: int
    cut_off: bool = False
    """The scan ended before the paper did. Set by the stage ``paper``."""

    def px(self, millimetres: float) -> int:
        """Millimetres in whole pixels, at least 1."""
        return max(1, round(millimetres * self.dpi / MM_PER_INCH))

    def mm2(self, pixels: float) -> float:
        """A number of pixels as an area in square millimetres."""
        return pixels * (MM_PER_INCH / self.dpi) ** 2

    def kept(self) -> list[Side]:
        """The sides that go into the PDF."""
        return [side for side in self.sides if not side.dropped]
