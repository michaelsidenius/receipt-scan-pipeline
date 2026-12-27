"""Makes print clearer: faded print is strengthened, other print gets a little more contrast.

A page is often faded in some places only, therefore this is decided place by place, by how
dark the strokes are there. Faded print of thermal paper is brown and full of gaps. It shows
best in the blue channel. The gaps are closed by a slight blur, the strokes thickened, then the
contrast is raised. Coloured print, for example a logo, keeps its colours, and a grey bar with
print on it stays grey: made black, it would hide the print.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

from ..images import Floats, average_where, disk, shrink, to_pixels
from ..model import Mask, Pixels, Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Making print clearer."""

    faded_from: float = option(0.20, "Strokes up to this tone (0-1) are not faded.", minimum=0, maximum=1)
    faded_fully: float = option(
        0.28, "Strokes from this tone on (0-1) are strengthened fully; in between partly.", minimum=0.01, maximum=1
    )
    area_mm: float = option(4.0, "How big an area is judged by its average.", minimum=0.5, maximum=100)
    colourful: float = option(
        0.25, "Colours that differ by more than this (0-1) are kept as they are.", minimum=0, maximum=1
    )
    bar_mm: float = option(
        3.5, "Print wider and higher than this can be a bar with print on it. 0 = there are none.", minimum=0, maximum=100
    )
    print_below: float = option(0.843, "What is darker than this (0-1) counts as print.", minimum=0, maximum=1)
    blur_mm: float = option(0.06, "Faded print: blur that closes gaps in the strokes.", minimum=0, maximum=1)
    thicken_mm: float = option(0.127, "Faded print: strokes grow by this on every side.", minimum=0, maximum=1)
    faded_black: float = option(0.40, "Faded print: this tone becomes black.", minimum=0, maximum=1)
    faded_white: float = option(0.93, "Faded print: this tone becomes white.", minimum=0.01, maximum=1)
    black: float = option(0.12, "Other print: this tone becomes black.", minimum=0, maximum=1)
    white: float = option(0.93, "Other print: this tone becomes white.", minimum=0.01, maximum=1)
    darken: float = option(0.75, "Other print: gamma; below 1 makes the middle tones darker.", minimum=0.1, maximum=5)


HALFTONE_MM = 0.35
"""Grey is printed as dots that are at most this far apart."""
BAR_CONTRAST = 0.3
"""Print on a bar is darker than the bar by at least this much. Faded bar codes and logos stay below 0.3."""


def _enlarge(values: Floats, image: Pixels) -> Floats:
    height, width = image.shape[:2]
    return np.asarray(Image.fromarray(values).resize((width, height), Image.BILINEAR))


def stroke_tone(image: Pixels, dpi: int, settings: Settings) -> tuple[Floats, Floats]:
    """How dark the strokes are around each place, 0-1, and how much print there is, at half size."""
    half = shrink(image, 2).min(2).astype(np.float32) / 255
    # The middle of a stroke tells how dark it is; its edges are always paler.
    core = ndimage.minimum_filter(half, size=3, mode="nearest")
    return average_where(core, half < settings.print_below, settings.area_mm * dpi / 25.4 / 2 / 2)


def bars(image: Pixels, dpi: int, settings: Settings) -> Mask:
    """Grey areas with darker print on them, at half size. Faded solid print, for example a logo, is not one."""
    half = shrink(image, 2).min(2).astype(np.float32) / 255
    printed = half < settings.print_below
    scale = dpi / 2 / 25.4
    size = max(3, round(settings.bar_mm * scale))
    # Bars are often printed as dots. The first step joins them, the second leaves only large areas.
    joined = ndimage.binary_closing(printed, structure=disk(max(1.0, HALFTONE_MM / 2 * scale)))
    middles = ndimage.minimum_filter(joined, size=size, mode="constant")
    areas: Mask = ndimage.maximum_filter(middles, size=size + 2, mode="constant")
    labels, count = ndimage.label(areas)
    if not count:
        return areas
    # The average over some dots: grey for the bar, dark for the strokes on it.
    tone = ndimage.uniform_filter(half, size=max(3, round(HALFTONE_MM * scale)), mode="nearest")
    result: Mask = np.zeros_like(areas)
    for number, box in enumerate(ndimage.find_objects(labels), start=1):
        inside = labels[box] == number
        dark, middle = np.percentile(tone[box][inside], [2, 50])
        if middle > settings.faded_from and middle - dark > BAR_CONTRAST:
            result[box] |= inside
    return result


def fading(image: Pixels, dpi: int, settings: Settings) -> Floats:
    """How much to strengthen each place: 0 = not at all, 1 = fully."""
    tone, amount = stroke_tone(image, dpi, settings)
    reach = max(0.01, settings.faded_fully - settings.faded_from)
    weight = np.clip((tone - settings.faded_from) / reach, 0, 1)
    weight[amount < 1e-4] = 0
    small = shrink(image, 2).astype(np.float32) / 255
    coloured = ndimage.binary_opening(small.max(2) - small.min(2) > settings.colourful, structure=np.ones((2, 2)))
    coloured = ndimage.binary_dilation(coloured, structure=disk(3))
    weight[coloured] = 0
    if settings.bar_mm:
        weight[bars(image, dpi, settings)] = 0
    return _enlarge(weight.astype(np.float32), image)


def solid_strokes(image: Pixels, dpi: int, blur_mm: float, thicken_mm: float) -> Floats:
    """The blue channel, 0-1, with the gaps in faded strokes closed and the strokes thicker."""
    blur = blur_mm * dpi / 25.4
    blue = image[:, :, 2].astype(np.float32) / 255
    blue = ndimage.gaussian_filter(blue, blur, mode="nearest")
    blue = ndimage.minimum_filter(blue, footprint=disk(thicken_mm * dpi / 25.4), mode="nearest")
    result: Floats = ndimage.gaussian_filter(blue, blur, mode="nearest")
    return result


def strengthen(image: Pixels, dpi: int, settings: Settings) -> Floats:
    """The page as if all of it were faded: solid dark strokes, 0-1, without colour."""
    blue = solid_strokes(image, dpi, settings.blur_mm, settings.thicken_mm)
    result: Floats = np.clip((blue - settings.faded_black) / max(0.01, settings.faded_white - settings.faded_black), 0, 1)
    return result


def add_contrast(image: Pixels, settings: Settings) -> Floats:
    """Darker print and whiter paper, 0-1; colours stay."""
    tones = (np.arange(256) / 255 - settings.black) / max(0.01, settings.white - settings.black)
    table = (np.clip(tones, 0, 1) ** (1 / settings.darken)).astype(np.float32)
    result: Floats = table[image]
    return result


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    for side in sheet.kept():
        weight = fading(side.image, sheet.dpi, settings)
        printed = side.image.min(2) < settings.print_below * 255
        side.notes["faded_percent"] = round(100 * float(weight[printed].mean())) if printed.any() else 0
        page = add_contrast(side.image, settings)
        if weight.any():
            strong = strengthen(side.image, sheet.dpi, settings)[:, :, None]
            page += weight[:, :, None] * (strong - page)
        side.image = to_pixels(page)
