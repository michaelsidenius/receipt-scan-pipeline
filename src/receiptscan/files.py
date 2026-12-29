"""Reads receipts that are files already: photos, scans, PDF files made of images."""

from __future__ import annotations

import datetime
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pikepdf
from PIL import Image, ImageOps

from . import pdf
from .settings import Config
from .text import layer, recognise
from .text.model import Page, ReadError, Reading

USUAL_DPI = 300
"""For images that do not say how big they are."""


@dataclass(frozen=True)
class Document:
    """One receipt."""

    pages: list[Page]
    data: bytes
    """As a PDF; the untouched file if it was one."""


def _page(picture: Image.Image, dpi: int) -> Page:
    pixels = np.asarray(picture.convert("RGB"))
    return Page(pixels, pixels, dpi)


def _turned(page: pikepdf.Page) -> bool:
    values: Any = page.obj
    return int(values.get("/Rotate", 0)) % 360 != 0


def _from_pdf(data: bytes, path: Path) -> list[Page]:
    pages = []
    with pikepdf.open(io.BytesIO(data)) as document:
        for number, page in enumerate(document.pages, start=1):
            # What belongs to a layer lies over the page, or is hidden: not the page itself.
            images = [image for image in page.images.values() if "/OC" not in image]
            if len(images) != 1 or _turned(page):
                # Positions on the image are only positions on the page if the image is all there is.
                raise ReadError(f"{path}: page {number} is not a single upright image")
            picture = pikepdf.PdfImage(images[0]).as_pil_image()
            left, _, right, _ = pdf.media_box(page)
            pages.append(_page(picture, max(1, round(picture.width / (right - left) * 72))))
    return pages


def load(path: Path, config: Config) -> Document:
    """A receipt from a file. Raises ReadError if it is of no use, OSError if it cannot be read."""
    data = path.read_bytes()
    try:
        if data.startswith(b"%PDF"):
            return Document(_from_pdf(data, path), data)
        with Image.open(io.BytesIO(data)) as file:
            dpi = round(float(file.info.get("dpi", (0, 0))[0]))
            # Phones store the picture as the sensor saw it, and which way is up beside it.
            page = _page(ImageOps.exif_transpose(file) or file, dpi if dpi >= 100 else USUAL_DPI)
    except (pikepdf.PdfError, Image.DecompressionBombError, OSError, ValueError, NotImplementedError) as error:
        raise ReadError(f"{path}: {error}") from error
    return Document([page], pdf.make_pdf([(page.image, page.dpi)], config.pdf.jpeg_quality, path.stem, None))


def read(path: Path, config: Config) -> tuple[bytes, Reading]:
    """The receipt as a PDF with searchable text, and what stands on it. Raises ReadError or OSError."""
    document = load(path, config)
    reading = recognise.recognise(document.pages, config, datetime.date.today())
    if reading is None:
        raise ReadError(f"{path}: no reader could read it")
    return layer.add_text(document.data, reading.pages), reading
