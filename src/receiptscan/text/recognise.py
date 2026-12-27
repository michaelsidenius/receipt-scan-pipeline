"""Reads a receipt with the first reader that can, and checks what it found."""

from __future__ import annotations

import dataclasses
import datetime
import logging
from collections.abc import Sequence

from ..settings import Config
from . import checks, readers
from .model import Page, ReadError, Reading

log = logging.getLogger("receiptscan")


def recognise(pages: Sequence[Page], config: Config, scanned: datetime.date) -> Reading | None:
    """What stands on the pages of one receipt that was scanned on a certain day.

    None if no reader is chosen or none could do it. Each failure is logged; it never raises one.
    """
    if not pages:
        return None
    context = readers.Context(config.processing.languages)
    for name in config.text.readers:
        try:
            reading = readers.load(name).read(pages, config.readers[name], context)
        except ReadError as error:
            log.warning("reader %s: %s", name, error)
            continue
        if reading.details:
            doubts = checks.check(reading.details, reading.pages, scanned, config.text.tax_rates, config.text.max_age_years)
            reading = dataclasses.replace(reading, doubts=doubts)
        log.info("text: %s", summary(reading))
        return reading
    return None


def summary(reading: Reading) -> str:
    """For the log: how much was read and what is doubtful, but nothing of what the receipt says."""
    spans = sum(len(page.spans) for page in reading.pages)
    cut = "" if all(page.complete for page in reading.pages) else ", not all of it"
    doubts = ", ".join(f"{doubt.detail}: {doubt.reason}" for doubt in reading.doubts)
    details = "" if reading.details is None else f"; doubts: {doubts or 'none'}"
    return f"{spans} pieces by {reading.reader}{cut}{details}"
