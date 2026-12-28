"""Image operations that more than one stage needs. All sizes are in pixels."""

from __future__ import annotations

import io

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage

from .model import Mask, Pixels

Floats = NDArray[np.float32]


def gray(image: Pixels) -> Floats:
    """Lightness, 0 to 1."""
    weights = np.array([0.299, 0.587, 0.114], dtype=np.float32) / 255
    result: Floats = image.astype(np.float32) @ weights
    return result


def to_pixels(values: Floats) -> Pixels:
    """0 to 1 as an 8 bit image; values outside are cut off."""
    result: Pixels = (np.clip(values, 0, 1) * 255 + 0.5).astype(np.uint8)
    return result


def as_jpeg(picture: Image.Image, quality: int, dpi: int) -> bytes:
    """The picture as a JPEG file, as small as it can be without losing more, and with the colours in full."""
    for optimize in (True, False):
        buffer = io.BytesIO()
        try:
            picture.save(buffer, "JPEG", quality=quality, subsampling=0, dpi=(dpi, dpi), optimize=optimize)
            return buffer.getvalue()
        except OSError:
            # An optimized file must fit into memory that Pillow sets aside for one byte per pixel or so.
            # Grain, as on recycled paper, can need more; without optimizing the file is written in parts.
            if not optimize:
                raise
    raise AssertionError("one of the two ways returns or raises")


def as_png(picture: Image.Image, dpi: int) -> bytes:
    """The picture as a PNG file, which loses nothing."""
    buffer = io.BytesIO()
    picture.save(buffer, "PNG", dpi=(dpi, dpi))
    return buffer.getvalue()


def shrink(image: Pixels, factor: int) -> Pixels:
    """Smaller by a whole number: every new pixel is the average of a square."""
    if factor <= 1:
        return image
    return np.asarray(Image.fromarray(image).reduce(factor))


def ink_box(ink: Mask, smallest: int = 4) -> tuple[slice, slice] | None:
    """The rectangle around all marks of at least ``smallest`` pixels; None if there are none."""
    labels, count = ndimage.label(ink, structure=np.ones((3, 3)))
    if not count:
        return None
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    marks = sizes[labels] >= smallest
    rows, columns = np.flatnonzero(marks.any(1)), np.flatnonzero(marks.any(0))
    if not len(rows):
        return None
    return slice(int(rows[0]), int(rows[-1]) + 1), slice(int(columns[0]), int(columns[-1]) + 1)


def enlarge(mask: Mask, factor: int, shape: tuple[int, ...]) -> Mask:
    """A mask found on an image made smaller with ``shrink``, for the image itself (rows, columns)."""
    large = np.repeat(np.repeat(mask, factor, 0), factor, 1)
    missing = [(0, max(0, wanted - there)) for wanted, there in zip(shape, large.shape)]
    return np.pad(large, missing, mode="edge")[: shape[0], : shape[1]]


def average_where(values: Floats, where: Mask, spread: float) -> tuple[Floats, Floats]:
    """The average around each pixel of the values in some places only, and how many such places are near, 0-1.

    ``spread`` is the standard deviation of the area that counts.
    """
    chosen = where.astype(np.float32)
    amount = ndimage.gaussian_filter(chosen, spread, mode="constant", truncate=2.5)
    total = ndimage.gaussian_filter(chosen * values, spread, mode="constant", truncate=2.5)
    return total / np.maximum(amount, 1e-6), amount


def rotate(image: Pixels, degrees: float) -> Pixels:
    """Turned clockwise; the image grows, and the new corners are white."""
    quarter = degrees / 90
    if quarter == int(quarter):
        return np.ascontiguousarray(np.rot90(image, -int(quarter)))
    turned = Image.fromarray(image).rotate(-degrees, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    return np.asarray(turned)


def border(image: Pixels, width: int) -> Pixels:
    """With a white frame around it."""
    return np.pad(image, ((width, width), (width, width), (0, 0)), constant_values=255)


def disk(radius: float) -> Mask:
    """A filled circle, as the shape for morphology."""
    size = int(radius)
    y, x = np.mgrid[-size : size + 1, -size : size + 1]
    result: Mask = x * x + y * y <= radius * radius
    return result
