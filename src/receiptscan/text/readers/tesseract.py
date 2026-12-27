"""Reads the cleaned pages with tesseract: on this computer, without a network, text only.

Good on clear print. On faded print it misses a lot, and it does not know what the text means.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from ... import ocr
from ...settings import option
from ..model import Page, PageText, ReadError, Reading, Span
from . import Context


@dataclass(frozen=True)
class Settings:
    """Reading with tesseract, on this computer."""

    min_confidence: float = option(30, "Words that tesseract is less sure of are left out.", minimum=0, maximum=100)


def _read_page(page: Page, settings: Settings, context: Context) -> PageText:
    height, width = page.image.shape[:2]
    return PageText(
        tuple(
            Span(word.text, (word.left / width, word.top / height, word.right / width, word.bottom / height))
            for word in ocr.read_words(page.image, context.languages, page.dpi)
            if word.confidence >= settings.min_confidence and word.right > word.left and word.bottom > word.top
        )
    )


def check(settings: Settings, context: Context) -> str:
    """Whether tesseract is there and knows the languages."""
    try:
        missing = ocr.missing_languages(context.languages)
    except ocr.OcrError as error:
        raise ReadError(str(error)) from error
    if missing:
        raise ReadError(f"languages missing: {', '.join(missing)}")
    return context.languages


def read(pages: Sequence[Page], settings: Settings, context: Context) -> Reading:
    """See the text at the top of this file."""
    try:
        # tesseract is a program of its own, so the pages can be read at the same time.
        with ThreadPoolExecutor(max_workers=max(1, len(pages))) as pool:
            return Reading("tesseract", tuple(pool.map(lambda page: _read_page(page, settings, context), pages)))
    except ocr.OcrError as error:
        raise ReadError(str(error)) from error
