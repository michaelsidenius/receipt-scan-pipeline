"""Puts finished pages into one PDF file, each page as big as the paper."""

from __future__ import annotations

import io
from collections.abc import Iterable
from datetime import datetime

import img2pdf
import numpy as np
from PIL import Image

from .model import Pixels


def has_colour(image: Pixels) -> bool:
    """Whether the colours differ anywhere by more than noise."""
    small = image[::2, ::2].astype(np.int16)
    difference = small.max(2) - small.min(2)
    return bool(np.count_nonzero(difference > 24) > 20)


def encode_page(image: Pixels, dpi: int, quality: int) -> bytes:
    """One page as JPEG; gray if it has no colours, which is smaller."""
    picture = Image.fromarray(image)
    if not has_colour(image):
        picture = picture.convert("L")
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=quality, subsampling=0, dpi=(dpi, dpi), optimize=True)
    return buffer.getvalue()


def make_pdf(pages: Iterable[tuple[Pixels, int]], quality: int, title: str, created: datetime | None) -> bytes:
    """The PDF file with these images, given with their resolution.

    ``created`` is the time of the scan. The same pages always give the same file.
    """
    encoded = [encode_page(image, dpi, quality) for image, dpi in pages]
    dates = {"creationdate": created, "moddate": created} if created else {"nodate": True}
    result: bytes = img2pdf.convert(encoded, title=title, producer="receiptscan", engine=img2pdf.Engine.internal, **dates)
    return result
