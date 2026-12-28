"""Reads a receipt with the first reader that can, and checks what it found."""

from __future__ import annotations

import dataclasses
import datetime
import logging
from collections.abc import Sequence

from ..settings import Config
from . import checks, keywords, readers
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
        reading = examine(reading, config, scanned)
        log.info("text: %s", summary(reading))
        return reading
    return None


def examine(reading: Reading, config: Config, scanned: datetime.date) -> Reading:
    """The reading with what the text says about the details: the sign of the amounts, and the doubts."""
    details, text = reading.details, config.text
    if details is None:
        return reading
    if keywords.is_refund(reading.pages, text.refund_words, details.total):
        details = keywords.as_refund(details)
    tip = keywords.tip(reading.pages, text.tip_words)
    doubts = checks.check(details, reading.pages, scanned, text.tax_rates, text.max_age_years, tip=tip)
    return dataclasses.replace(reading, details=details, doubts=doubts)


def summary(reading: Reading) -> str:
    """For the log: how much was read and what is doubtful, but nothing of what the receipt says."""
    spans = sum(len(page.spans) for page in reading.pages)
    cut = "" if all(page.complete for page in reading.pages) else ", not all of it"
    doubts = ", ".join(f"{doubt.detail}: {doubt.reason}" for doubt in reading.doubts)
    details = "" if reading.details is None else f"; doubts: {doubts or 'none'}"
    return f"{spans} pieces by {reading.reader}{cut}{details}"
