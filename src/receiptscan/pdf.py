"""Puts finished pages into one PDF file, each page as big as the paper."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

import img2pdf
import numpy as np
import pikepdf
from PIL import Image

from .images import as_jpeg
from .model import Pixels


def has_colour(image: Pixels) -> bool:
    """Whether the colours differ anywhere by more than noise."""
    small = image[::2, ::2].astype(np.int16)
    difference = small.max(2) - small.min(2)
    return bool(np.count_nonzero(difference > 24) > 20)


def encode_page(image: Pixels, dpi: int, quality: int, true_colours: bool = False) -> bytes:
    """One page as JPEG; gray if it has no colours worth keeping, which is smaller, unless ``true_colours`` is set."""
    picture = Image.fromarray(image)
    if not true_colours and not has_colour(image):
        picture = picture.convert("L")
    return as_jpeg(picture, quality, dpi)


def make_pdf(
    pages: Iterable[tuple[Pixels, int]], quality: int, title: str, created: datetime | None, true_colours: bool = False
) -> bytes:
    """The PDF file with these images, given with their resolution.

    ``created`` is the time of the scan. The same pages always give the same file.
    """
    encoded = [encode_page(image, dpi, quality, true_colours) for image, dpi in pages]
    dates = {"creationdate": created, "moddate": created} if created else {"nodate": True}
    result: bytes = img2pdf.convert(encoded, title=title, producer="receiptscan", engine=img2pdf.Engine.internal, **dates)
    return result


def media_box(page: pikepdf.Page) -> tuple[float, float, float, float]:
    """Left, bottom, right and top of a page in points."""
    values: Any = page.mediabox
    left, bottom, right, top = (float(value) for value in values)
    return left, bottom, right, top


def write_over(page: pikepdf.Page, commands: bytes) -> None:
    """Adds to what a page shows. Neither the old content nor the new one can change how the other looks."""
    page.contents_add(b"q\n", prepend=True)
    page.contents_add(b"\nQ\nq\n" + commands + b"\nQ")
