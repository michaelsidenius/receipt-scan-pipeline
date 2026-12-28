"""Finds the paper in the scan, lines up its two sides, and evens out the brightness.

For scanners that show a background around the paper that differs from it. Afterwards

* both images show the same rectangle of paper, the second one mirrored, so that a place on
  one side is found on the other by turning the row around;
* bare paper has the level ``PAPER_LEVEL`` in all three colours;
* ``side.outside`` tells where there is no paper: around it, the shadow along its edge included, and in punched holes;
* ``sheet.cut_off`` tells whether the scan ended before the paper did.
"""

from __future__ import annotations

from dataclasses import dataclass
from operator import itemgetter

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from ..images import Floats, disk, enlarge, shrink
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
    hole_spacing_mm: float = option(
        80,
        "Punched holes this far apart become white (ISO 838: 80, North America: 108). 0 = leave them.",
        minimum=0,
        maximum=300,
    )
    hole_shadow_mm: float = option(2.7, "Width of the shadow in a hole.", minimum=0, maximum=20)
    end_visible: bool = option(
        False, "A complete scan shows some background below the paper; if there is none, its end is missing."
    )


WORK_DPI = 75
"""Resolution for finding the edges; enough, and quick."""
SMOOTH_ROWS = 41
"""Rows or columns averaged for the position of an edge: dents and curled corners are smoothed over."""
CUT_INK = 0.6
"""Print is darker than this part of the tone of the paper beside it."""
CUT_STROKES = 4
"""Letters are cut if this many strokes cross the line. Of 2600 edges, 16 had so many, and dirt or tears at most 2 or 3."""
STROKE_ROWS = 6
"""A stroke is not longer than this (at WORK_DPI); a crease or the dark edge itself is."""
EDGE_PERCENT = 40
"""The edge is where it is seen in this part of the lines around; letters hide it in some."""
MIN_PAPER = 60
"""Fewer rows or columns with paper (at WORK_DPI) than this are not a sheet of paper."""
HOLE_MM = (1.5, 8.0)
"""Smallest and largest width of the part of a hole that has the tone of the background; the rest is shadow."""
HOLE_FROM_EDGE_MM = 16.0
"""Punched holes are at most this far from the edge of the paper (ISO 838: 12)."""
HOLE_TOLERANCE_MM = 2.0
"""How far the distance of two holes can be from the expected one."""
CUT_WIDTH = 0.75
"""Paper as wide as this part of its usual width in the last row was cut off by the scanner, not torn off."""


@dataclass(frozen=True)
class Found:
    """What is known about one side, at a lower resolution."""

    outside: Mask
    """Around the paper."""
    background: Mask
    """Looks like the background, wherever it is."""
    factor: int
    """How many pixels of the image one pixel of the masks is, in both directions."""

    @property
    def cut_off(self) -> bool:
        """Whether the paper goes on in the last row."""
        widths = (~self.outside).sum(1)
        return bool(widths[-1] >= CUT_WIDTH * np.median(widths[widths > 0]))


def _running_median(values: NDArray[np.intp]) -> NDArray[np.intp]:
    result: NDArray[np.intp] = ndimage.median_filter(values, size=SMOOTH_ROWS, mode="nearest")
    return result


def _paper_mask(small: Floats, background: float, contrast: float) -> tuple[Mask, Mask]:
    """Where the image differs from the background around the paper, and where it is lighter than it."""
    margin = max(4, small.shape[1] // 40)
    around = np.median(np.concatenate([small[:, :margin], small[:, -margin:]], axis=1), axis=1)
    # Only what looks like the background is one: wide paper covers the margins.
    covered = np.abs(around - background).max(1) > contrast
    around[covered] = background
    difference = small - around[:, None]
    differs: Mask = ndimage.median_filter(np.abs(difference).max(2) > contrast, size=5)
    return differs, difference.min(2) > contrast


def _paper_from(first: NDArray[np.intp], small: Floats, light: Mask, shadow: int) -> NDArray[np.intp]:
    """Where the paper starts in every line, given where the shadow in front of it starts.

    The shadow is narrower in some places than in others, so taking away its full width takes a strip of the paper, too.
    That is welcome, since edges are often dirty or torn, unless a shop prints up to the edge. If that cuts letters,
    the edge itself is looked for: white paper is lighter than the background, and the shadow is darker.
    """
    usual = first + shadow
    around = np.minimum(usual[:, None] + np.arange(-1, 2), small.shape[1] - 1)
    tone = np.take_along_axis(small.mean(2), around, axis=1)
    band = np.take_along_axis(light, np.minimum(first[:, None] + np.arange(shadow + 1), light.shape[1] - 1), axis=1)
    seen = np.where(band.any(1), band.argmax(1), shadow)
    # A letter at the edge hides it, so the lines around tell.
    edge: NDArray[np.intp] = first + ndimage.percentile_filter(seen, EDGE_PERCENT, size=SMOOTH_ROWS, mode="nearest")
    cut = (tone < CUT_INK * np.percentile(tone, 70)).all(1) & (edge < usual - 1)
    starts = np.flatnonzero(np.diff(np.concatenate([[0], cut.astype(np.int8), [0]])))
    strokes = np.count_nonzero(starts[1::2] - starts[::2] <= STROKE_ROWS)
    return edge if strokes >= CUT_STROKES else usual


def find_paper(image: Pixels, dpi: int, settings: Settings) -> Found | None:
    """Tells paper from background. None = no paper found."""
    factor = max(1, round(dpi / WORK_DPI))
    small = shrink(image, factor).astype(np.float32) / 255
    paper, light = _paper_mask(small, settings.background, settings.contrast)
    outside = np.zeros_like(paper)
    scale = dpi / factor / 25.4
    # Rows first, then columns: in each, the paper lies between the first and the last mark.
    for turned, mask, out, shadow_mm in (
        (False, paper, outside, settings.shadow_side_mm),
        (True, paper.T, outside.T, settings.shadow_end_mm),
    ):
        tones, bright = (small.swapaxes(0, 1), light.T) if turned else (small, light)
        shadow, length = round(shadow_mm * scale), mask.shape[1]
        used = mask.sum(1) >= 8
        lines = np.flatnonzero(used)
        if len(lines) < MIN_PAPER:
            return None
        first = _running_median(mask[lines].argmax(1))
        last = _running_median(length - 1 - mask[lines][:, ::-1].argmax(1))
        # An edge at the border of the scan has no shadow.
        start = _paper_from(first, tones[lines], bright[lines], shadow)
        end = length - 1 - _paper_from(length - 1 - last, tones[lines][:, ::-1], bright[lines][:, ::-1], shadow)
        first = np.where(first > 1, start, 0)
        last = np.where(last < length - 2, end, length - 1)
        position = np.arange(length)
        out[lines] |= (position < first[:, None]) | (position > last[:, None])
        out[~used] = True
    return Found(outside, ~paper, factor)


def find_holes(background: Mask, outside: Mask, dpi: float, settings: Settings) -> Mask:
    """Punched holes with the shadow in them. ``background`` is True where both sides show the background.

    Shaded paper can have the same tone, by chance even on both sides. So only spots count that have another one
    at the distance of a hole punch, both near an edge of the paper. Print is lost if anything else counts.
    """
    scale = dpi / 25.4
    smallest, largest = (size * scale for size in HOLE_MM)
    labels, _ = ndimage.label(background)
    from_edge = ndimage.distance_transform_edt(np.pad(~outside, 1))[1:-1, 1:-1]
    spots = []
    for number, box in enumerate(ndimage.find_objects(labels), start=1):
        sides = [part.stop - part.start for part in box]
        row, column = ((part.start + part.stop - 1) / 2 for part in box)
        near = from_edge[round(row), round(column)] <= HOLE_FROM_EDGE_MM * scale
        if smallest <= min(sides) and max(sides) <= largest and near:
            spots.append((number, row, column))
    paired = [
        number
        for number, row, column in spots
        if any(
            abs(np.hypot(row - other[1], column - other[2]) / scale - settings.hole_spacing_mm) <= HOLE_TOLERANCE_MM
            for other in spots
        )
    ]
    holes = np.isin(labels, paired) if paired else np.zeros_like(background)
    # The shadow is part of the hole, but too dark for the background.
    result: Mask = ndimage.binary_dilation(holes, structure=disk(settings.hole_shadow_mm * scale)) if paired else holes
    return result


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
    found = [find_paper(side.image, sheet.dpi, settings) for side in sheet.sides]
    for side, one in zip(sheet.sides, found):
        side.notes["paper_found"] = one is not None
    # The side that is read first ends first, so a scan is complete if one of them shows the end.
    sheet.cut_off = settings.end_visible and all(one is not None and one.cut_off for one in found)
    masks = [
        np.zeros(side.image.shape[:2], bool) if one is None else enlarge(one.outside, one.factor, side.image.shape)
        for side, one in zip(sheet.sides, found)
    ]
    if len(sheet.sides) == 2 and sheet.sides[0].image.shape == sheet.sides[1].image.shape:
        _line_up(sheet, found, masks, settings)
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


def _line_up(sheet: Sheet, found: list[Found | None], masks: list[Mask], settings: Settings) -> None:
    """Brings the second side to the rows of the first, cuts out the paper, and takes out its holes."""
    first, second = sheet.sides
    rows = round(settings.sensor_offset_mm * sheet.dpi / 25.4)
    second.reshape(lambda image: _shifted(image, rows, round(settings.background * 255)).astype(np.uint8))
    masks[1] = _shifted(masks[1], rows, True).astype(bool)
    if settings.hole_spacing_mm and found[0] is not None and found[1] is not None:
        factor = found[0].factor
        both = found[0].background & _shifted(found[1].background, round(rows / factor), True).astype(bool)[:, ::-1]
        holes = find_holes(both, found[0].outside, sheet.dpi / factor, settings)
        if holes.any():
            large = enlarge(holes, factor, first.image.shape)
            masks[0], masks[1] = masks[0] | large, masks[1] | large[:, ::-1]
            first.notes["holes"] = second.notes["holes"] = int(ndimage.label(holes)[1])
    inside = ~masks[0] | ~masks[1][:, ::-1]
    box = _box(inside)
    if box:
        mirrored = box[0], slice(inside.shape[1] - box[1].stop, inside.shape[1] - box[1].start)
        for side, mask, cut in zip(sheet.sides, masks, (box, mirrored)):
            side.reshape(itemgetter(cut))
            side.outside = mask[cut]


def _box(inside: Mask) -> tuple[slice, slice] | None:
    rows, columns = np.flatnonzero(inside.any(1)), np.flatnonzero(inside.any(0))
    if not len(rows):
        return None
    return slice(int(rows[0]), int(rows[-1]) + 1), slice(int(columns[0]), int(columns[-1]) + 1)
