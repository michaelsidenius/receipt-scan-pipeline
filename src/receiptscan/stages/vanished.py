"""Brings back print that has nearly vanished, on sides that would be left out as empty.

Thermal paper can fade until its print is hardly darker than the paper: the page looks blank to the eye, and ``tone``
makes it white. On such a page there is no black print to compare with, so ``clarify`` and ``pale_print`` do not help.
Without this stage, nothing is delivered but a white page, or only the back with its logos.

Print is told from the shadows of folds by its width: a closing with a window wider than a stroke gives the paper
without print, and what the page is darker than that is print, or grain. Most empty sides are really empty, and must not
turn into pages full of grain. So two things are asked:

* Can words be read there? On empty sides nobody finds more than a few.
* Does it look more like the front of a receipt than the other side? If not, it is a back with pale small print.

If both sides are nearly empty, both are drawn, and the one that looks more like a front is taken. The strength of the marks
does not tell: a pale blue advertisement on the back is stronger than what is left of the front. The print of the other side
that shines through does no harm, because nobody can read it in mirror writing.
"""

from __future__ import annotations

import functools
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from ..images import Floats, average_where, gray, rotate, to_pixels
from ..model import MM_PER_INCH, Mask, Pixels, Sheet, Side, Word
from ..settings import option
from . import Context, order
from .orientation import clear_words


@dataclass(frozen=True)
class Settings:
    """Bringing back print that has nearly vanished."""

    ink_mm2: float = option(5.0, "A side with less print than this is looked at.", minimum=0)
    ink_below: float = option(0.55, "Print is darker than this (0-1).", minimum=0, maximum=1)
    stroke_mm: float = option(1.2, "Marks wider than this are folds or shadows, not strokes.", minimum=0.2, maximum=10)
    blur_mm: float = option(0.125, "Blur against the grain of the paper.", minimum=0, maximum=1)
    faintest: float = option(
        0.015, "Print must be darker than the paper by at least this much (0-1).", minimum=0.001, maximum=1
    )
    words: int = option(
        4, "So many words must be readable afterwards, or the side stays as it was. Empty sides: up to 2.", minimum=1
    )
    word_confidence: float = option(60, "A readable word has at least this confidence.", minimum=0, maximum=100)


AREA_MM = 6.0
"""How strong the print is, is judged over areas of this size: it fades unevenly."""
DARKER = 1.3
"""What is darker than the average of the marks around by this factor becomes black."""
LETTER_MM2 = 0.12
"""Smaller marks that stand alone are grain."""
EDGE_MM = 1.2
"""So near to the edge of the paper, the shadow beside it is taken for print."""
REACH_MM = 0.6
"""Smaller marks so near to a letter belong to it: a decimal point must not get lost."""
VISIBLE = 0.85
"""A mark is what is darker than this."""


def marks(side: Side, dpi: int, settings: Settings) -> Floats:
    """How much darker than the paper around it each pixel is, 0-1, without marks that are wider than a stroke."""
    assert side.evened is not None
    scale = dpi / MM_PER_INCH
    page = ndimage.gaussian_filter(gray(side.evened.image), settings.blur_mm * scale, mode="nearest")
    size = 2 * round(settings.stroke_mm * scale / 2) + 1
    result: Floats = ndimage.grey_closing(page, size=(size, size), mode="nearest") - page
    return result


def draw(found: Floats, dpi: int, settings: Settings) -> Floats:
    """The marks as dark strokes on white, 0-1, all of them about equally dark."""
    print_ = found > settings.faintest
    if not print_.any():
        return np.ones_like(found)
    typical, _ = average_where(found, print_, AREA_MM * dpi / MM_PER_INCH / 2)
    black = np.maximum(typical, np.median(found[print_])) * DARKER
    white = settings.faintest * 0.7
    result: Floats = 1 - np.clip((found - white) / (black - white), 0, 1)
    return result


def without_dirt(page: Floats, outside: Mask | None, dpi: int) -> Floats:
    """The page without the grain that stands alone, and without marks that lie along the edge of the paper."""
    scale = dpi / MM_PER_INCH
    labels, count = ndimage.label(page < VISIBLE, structure=np.ones((3, 3)))
    if not count:
        return page
    size = np.bincount(labels.ravel(), minlength=count + 1)
    letters = size >= LETTER_MM2 * scale**2
    letters[0] = False
    edge = np.zeros(page.shape, dtype=np.bool_)
    if outside is not None and outside.any():
        framed = np.pad(outside, 1, constant_values=True)
        edge = ndimage.distance_transform_edt(~framed)[1:-1, 1:-1] <= EDGE_MM * scale
    along_edge = np.bincount(labels.ravel(), weights=edge.ravel(), minlength=count + 1) > size / 2
    letters &= ~along_edge
    near = ndimage.distance_transform_edt(~letters[labels]) <= REACH_MM * scale
    result: Floats = np.where(near & ~along_edge[labels], page, 1).astype(np.float32)
    return result


def as_page(tones: Floats) -> Pixels:
    """Gray tones, 0-1, as an image with three colours."""
    return to_pixels(np.repeat(tones[:, :, None], 3, axis=2))


def read_upright(page: Pixels, dpi: int, settings: Settings, context: Context) -> list[Word]:
    """The words of the page in the one of the two upright positions in which more of them are clear."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        readings = pool.map(lambda degrees: context.read_words(rotate(page, degrees), dpi), (0, 180))
        return max(readings, key=lambda words: clear_words(words, settings.word_confidence))


@dataclass(frozen=True)
class Finding:
    """What was found on a side that is nearly empty."""

    side: Side
    drawn: Floats
    """The marks as dark strokes, with all the grain."""
    page: Pixels
    """The same without what is dirt for sure."""
    words: list[Word]
    clear: int
    """How many of the words are clear."""


def find(side: Side, dpi: int, settings: Settings, context: Context) -> Finding:
    """Draws the marks of a side and reads them."""
    drawn = draw(marks(side, dpi, settings), dpi, settings)
    page = as_page(without_dirt(drawn, side.outside, dpi))
    words = read_upright(page, dpi, settings, context)
    return Finding(side, drawn, page, words, clear_words(words, settings.word_confidence))


def more_like_a_front(first: Finding, second: Finding) -> Finding:
    """The one with amounts and numbers, or if that does not decide it, the one with more clear words."""
    rules = order.Settings()
    if order.second_is_front(first.words, second.words, rules):
        return second
    if order.second_is_front(second.words, first.words, rules):
        return first
    return max(first, second, key=lambda finding: finding.clear)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    sides = sheet.kept()
    empty = [
        side
        for side in sides
        if side.evened is not None
        and sheet.mm2(int(np.count_nonzero(gray(side.image) < settings.ink_below))) < settings.ink_mm2
    ]
    if not empty:
        return
    # One after the other: drawing a long page takes much memory, and two empty sides are rare.
    findings = [find(side, sheet.dpi, settings, context) for side in empty]
    for finding in findings:
        finding.side.notes["vanished_words"] = finding.clear
    best = functools.reduce(more_like_a_front, findings)
    if best.clear < settings.words:
        return
    for other in sides:
        if other not in empty:
            printed = read_upright(other.image, sheet.dpi, settings, context)
            if not order.second_is_front(printed, best.words, order.Settings()):
                return
    best.side.notes["brought_back"] = True
    best.side.image, best.side.natural = best.page, as_page(best.drawn)
    best.side.evened = None
