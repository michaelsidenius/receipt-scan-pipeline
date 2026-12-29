"""Sends the sheets of a scan through the stages."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image

from . import ocr, stages
from .images import shrink
from .job import Job
from .model import Pixels, Sheet, Side
from .settings import Config

log = logging.getLogger("receiptscan")


def read_image(path: Path) -> Pixels:
    """A scanned page as an image, without the filling that some drivers add below the paper."""
    # A scan of a long page is no attack: the scanner decides how big it is.
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as file:
        return without_filling(np.asarray(file.convert("RGB")))


def without_filling(image: Pixels) -> Pixels:
    """Cuts off rows at the end that all have exactly one tone, as no sensor would deliver."""
    if len(image) < 2:
        return image
    sample = image[:, :: max(1, image.shape[1] // 200)].astype(np.int16)
    # JPEG files differ by a step or two inside an even area.
    even = np.abs(sample - sample[-1:, -1:]).max((1, 2)) <= 1
    measured = np.flatnonzero(~even)
    rows = int(measured[-1]) + 1 if len(measured) else len(image)
    return image[:rows] if len(image) - rows >= 16 else image


def load_sheets(pages: Sequence[Path], dpi: int, duplex: bool, config: Config) -> list[Sheet]:
    """Pages in the order of the scan as sheets; every second page is the other side."""
    per_sheet = 2 if duplex else 1
    factor = max(1, dpi // config.processing.dpi)
    sheets = []
    for start in range(0, len(pages), per_sheet):
        number = start // per_sheet + 1
        images = [shrink(read_image(page), factor) for page in pages[start : start + per_sheet]]
        if len(images) == 2 and images[0].shape[1] == images[1].shape[1]:
            # Both sides end at the same moment, but their filling was cut by itself.
            rows = max(len(image) for image in images)
            images = [np.pad(image, ((0, rows - len(image)), (0, 0), (0, 0)), mode="edge") for image in images]
        sides = [Side(f"sheet {number} side {index}", image) for index, image in enumerate(images, start=1)]
        sheets.append(Sheet(number, sides, dpi // factor))
    return sheets


def process(sheet: Sheet, config: Config) -> None:
    """Runs all stages on one sheet, in place, and logs what they found."""
    languages = config.processing.languages
    context = stages.Context(read_words=lambda image, dpi: ocr.read_words(image, languages, dpi))
    times = []
    for name in config.processing.stages:
        started = time.monotonic()
        stages.load(name).run(sheet, config.stages[name], context)
        times.append(f"{name} {time.monotonic() - started:.1f}")
    log.debug("sheet %d: seconds: %s", sheet.number, ", ".join(times))
    for side in sheet.sides:
        notes = ", ".join(f"{name}={value}" for name, value in side.notes.items())
        log.info("%s: %s%s", side.name, f"left out: {side.dropped}; " if side.dropped else "", notes)


def make_sheets(folder: Path, job: Job, config: Config) -> list[Sheet]:
    """The sheets of a job, processed."""
    sheets = load_sheets([folder / page for page in job.pages], job.dpi, job.duplex, config)
    for sheet in sheets:
        process(sheet, config)
    return sheets
