"""Did the cleaning do harm to a finished page? Then the page is mended.

The stages follow rules that were made for the receipts known so far, and a new kind of paper can break them: a coloured
field once became grey grain, and a shadow once took two letters along. Two kinds of harm are looked for:

* *Lost print.* The text was read from the untouched image, so where it stands, print must still be on the cleaned page.
  This is arithmetic alone. What is gone is put back from the untouched image; the rest of the page stays as it is.
* *Grain.* Arithmetic finds pages that became darker beside the text. Most of them are fine, for example faded logos that
  were made stronger, so a vision model is shown both images and decides. If it finds grain, too, the whole page is
  replaced by a gentler version of itself.

Neither is good at the work of the other: the model overlooks missing words and calls some good pages bad, arithmetic
cannot tell grain from a logo. docs/stages.md has the numbers.

A mended page has the same size and position as before, so text that was read already keeps its place.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np
from scipy import ndimage

from .images import gray, shrink, to_pixels
from .model import MM_PER_INCH, Pixels
from .settings import Config
from .stages import clarify
from .text import questions
from .text.model import Box, Page, PageText, ReadError
from .text.readers import ai
from .text.service import encode_image

log = logging.getLogger("receiptscan")

WINDOW_MM = 3.0
"""Lost print is looked for in pieces of this width, about one letter of a heading or two of small print."""
INK = 0.6
"""Print is darker than this part of the tone of the paper around it."""
INK_MM2 = 0.4
"""Less print than this in a window says nothing."""
STILL_THERE = 0.75
"""Print on the cleaned page is darker than this, 0-1."""
REACH_MM = 0.35
"""Cleaning can move the edge of a stroke by this much."""

SQUARE_MM = 0.34
"""Grain is measured on averages over squares of this size: single dots do not matter, how grey it looks does."""
SHADE_MM = 5.0
"""The tone of the paper is taken from an area of this size."""
GRAIN_AREA_MM = 3.0
"""Areas of this size are judged."""
GRAIN_TONE = 0.05
"""An area counts if the cleaning made it darker by this much on average, 0-1."""
TEXT_MARGIN_MM = 1.0
"""Text may become darker, and so may its closest surroundings."""

SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["noise"],
    "properties": {"noise": {"type": "boolean"}},
}
LONGEST_ANSWER = 3000
"""Tokens. The answer is one word, but some models think first."""


def missing_print(page: Page, text: PageText, least_left: float) -> list[Box]:
    """The places of text that lost print to the cleaning.

    ``least_left``: a stretch of 3 mm has lost its print if less than this part of it is still there, 0-1.
    """
    scale = page.dpi / MM_PER_INCH
    # A slight blur, so that the noise of the scanner on dark paper is not taken for print.
    natural = ndimage.gaussian_filter(gray(page.natural), 0.7)
    there = ndimage.minimum_filter(gray(page.image), size=2 * round(REACH_MM * scale) + 1) < STILL_THERE
    width = max(2, round(WINDOW_MM * scale))
    lost = []
    for span in text.spans:
        place = _pixels(span.box, natural.shape)
        area = natural[place]
        if not area.size:
            continue
        ink = area < INK * np.percentile(area, 90)
        kept = ink & there[place]
        for left in range(0, area.shape[1], width // 2):
            amount = np.count_nonzero(ink[:, left : left + width])
            left_over = np.count_nonzero(kept[:, left : left + width])
            if amount >= INK_MM2 * scale**2 and left_over < least_left * amount:
                lost.append(span.box)
                break
    return lost


def grain(page: Page, text: PageText) -> float:
    """How much of the page became darker by the cleaning although no text stands there, in percent."""
    factor = max(1, round(SQUARE_MM * page.dpi / MM_PER_INCH))
    scale = page.dpi / factor / MM_PER_INCH
    natural, cleaned = gray(shrink(page.natural, factor)), gray(shrink(page.image, factor))
    paper = ndimage.percentile_filter(natural, 80, size=max(3, round(SHADE_MM * scale)))
    darker = np.clip(natural / np.maximum(paper, 0.01), 0, 1) - cleaned
    beside = np.ones(natural.shape, dtype=np.float32)
    for span in text.spans:
        beside[_pixels(span.box, natural.shape, round(TEXT_MARGIN_MM * scale))] = 0
    size = max(3, round(GRAIN_AREA_MM * scale))
    amount = ndimage.uniform_filter(np.clip(darker, 0, 1) * beside, size)
    # Where nearly everything around is text, the little that is left must not count for the whole area.
    share = np.maximum(ndimage.uniform_filter(beside, size), 0.3)
    return 100 * float(np.mean(amount / share > GRAIN_TONE))


def looks_noisy(page: Page, config: Config) -> bool:
    """What the model says about the page. Raises ReadError if there is no answer."""
    settings = config.mend
    quality = config.readers["ai"].jpeg_quality
    answer = ai.connect(config.readers["ai"]).ask(
        settings.model,
        questions.load("grain", settings.question),
        [encode_image(page.natural, quality), encode_image(page.image, quality)],
        SCHEMA,
        effort=settings.effort,
        max_tokens=LONGEST_ANSWER,
    )
    try:
        return json.loads(answer.text)["noise"] is True
    except (ValueError, LookupError, TypeError) as error:
        raise ReadError(f"{settings.model}: no answer about the page") from error


def gentle(natural: Pixels, settings: clarify.Settings) -> Pixels:
    """A piece of an untouched page with white paper and darker print, everywhere in the same way.

    So nothing can get lost, but faded print stays faded, and stains stay, too.
    """
    # Every seventh pixel is enough to know the paper.
    paper = np.percentile(natural.reshape(-1, 3)[::7], 90, axis=0)
    evened = natural.astype(np.float32) / np.maximum(paper, 1).astype(np.float32)
    return to_pixels(clarify.add_contrast(to_pixels(evened), settings))


def put_back(page: Page, places: Iterable[Box], settings: clarify.Settings) -> Pixels:
    """The cleaned page with the print of the untouched one in some places. What is there already stays."""
    image = page.image.copy()
    for box in places:
        place = _pixels(box, image.shape, round(REACH_MM * page.dpi / MM_PER_INCH))
        image[place] = np.minimum(image[place], gentle(page.natural[place], settings))
    return image


def mend_pages(pages: Sequence[Page], texts: Sequence[PageText], config: Config) -> list[Page]:
    """The pages, with those mended that the cleaning did harm to; the others are the same objects.

    ``texts`` is what was read from the untouched images of these pages.
    """
    return [_mend_page(number, page, text, config) for number, (page, text) in enumerate(zip(pages, texts), start=1)]


def _mend_page(number: int, page: Page, text: PageText, config: Config) -> Page:
    settings, contrast = config.mend, config.stages["clarify"]
    if settings.model:
        share = grain(page, text)
        if share >= settings.grain_percent:
            try:
                noisy = looks_noisy(page, config)
            except ReadError as error:
                log.warning("page %d may have grain, but nobody could look at it: %s", number, error)
                noisy = False
            log.info("page %d: darker beside the text on %.0f %% of it, grain: %s", number, share, "yes" if noisy else "no")
            if noisy:
                return dataclasses.replace(page, image=gentle(page.natural, contrast))
    lost = missing_print(page, text, settings.least_left)
    if lost:
        log.info("page %d: print put back in %d places", number, len(lost))
        return dataclasses.replace(page, image=put_back(page, lost, contrast))
    return page


def check(config: Config) -> str:
    """For ``receiptscan doctor``: what is there. Raises ReadError if something is missing."""
    if not config.text.readers:
        raise ReadError("it needs somebody who reads the text: text.readers is empty")
    if not config.mend.model:
        return "lost print"
    questions.load("grain", config.mend.question)
    ai.require_models(config.readers["ai"], [config.mend.model])
    return f"lost print; grain with {config.mend.model}"


def _pixels(box: Box, shape: Sequence[int], margin: int = 0) -> tuple[slice, slice]:
    """A place on the page as rows and columns of an image of it."""
    left, top, right, bottom = box
    rows = slice(max(0, int(top * shape[0]) - margin), int(np.ceil(bottom * shape[0])) + margin)
    columns = slice(max(0, int(left * shape[1]) - margin), int(np.ceil(right * shape[1])) + margin)
    return rows, columns
