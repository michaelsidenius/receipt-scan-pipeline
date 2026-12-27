"""Reads the pages with vision models of an AI service, or of a server on this computer.

Two questions are asked at the same time, and best to two different models:

* the *lines* model copies all text and says where it stands;
* the *details* model finds shop, date, items and total.

Each has only the image, not the answer of the other. So where both have the same amount or date, two
independent readers agree, and that is what ``checks`` looks at.

The models get the natural image, not the cleaned one: on very faded paper there is more left to see in it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ...settings import option
from .. import answers, questions
from ..model import Details, Page, PageText, ReadError, Reading
from ..service import Service, encode_image, read_key
from . import Context

log = logging.getLogger("receiptscan")

LONGEST_LINES = 12_000
"""Tokens. A full page of small print needs about half."""
LONGEST_DETAILS = 6_000


@dataclass(frozen=True)
class Settings:
    """Reading with an AI service. The images are sent to it."""

    url: str = option("", "Address of a service with OpenAI's chat protocol, up to /v1. https, or http on this computer.")
    key_file: Path = option(Path(), 'File that holds the key of the service and nothing else. "" = no key.')
    lines_model: str = option("", "Model that copies the text. It must see images and know positions, as Qwen's do.")
    lines_effort: str = option("", 'How much it thinks first, for example none or low. "" = the service decides.')
    details_model: str = option("", 'Model that finds shop, date and amounts, best another one. "" = text only.')
    details_effort: str = option("", "The same as lines_effort, for this model.")
    lines_question: Path = option(Path(), 'File with another question for the text. "" = the one of the program.')
    details_question: Path = option(Path(), 'File with another question for the details. "" = the one of the program.')
    timeout: float = option(60, "Seconds for an answer, all attempts together.", minimum=5, maximum=900)
    attempts: int = option(3, "How often a busy service is asked.", minimum=1, maximum=10)
    jpeg_quality: int = option(90, "Quality of the images that are sent.", minimum=50, maximum=100)


def connect(settings: Settings) -> Service:
    """The service in the settings; nothing is sent yet. Raises ReadError if it cannot be used."""
    if not settings.url:
        raise ReadError("ai.url is not set")
    return Service(settings.url, read_key(settings.key_file), settings.timeout, settings.attempts)


def require_models(settings: Settings, wanted: Sequence[str]) -> None:
    """Asks the service whether it has these models, which costs nothing. Raises ReadError if not."""
    offered = connect(settings).models()
    missing = [model for model in wanted if model not in offered]
    if missing:
        raise ReadError(f"{settings.url} has no model {', '.join(missing)}; it has {', '.join(offered)}")


def _require_lines_model(settings: Settings) -> None:
    if not settings.lines_model:
        raise ReadError("ai.lines_model is not set")


def check(settings: Settings, context: Context) -> str:
    """Whether the service answers, accepts the key, and has the models. Costs nothing."""
    _require_lines_model(settings)
    wanted = [model for model in (settings.lines_model, settings.details_model) if model]
    require_models(settings, wanted)
    return f"{', '.join(wanted)} at {settings.url}"


def read(pages: Sequence[Page], settings: Settings, context: Context) -> Reading:
    """See the text at the top of this file. Without details, but with text, if only the lines succeed."""
    _require_lines_model(settings)
    service = connect(settings)
    images = [encode_image(page.natural, settings.jpeg_quality) for page in pages]
    usage: dict[str, dict[str, float]] = {}

    def lines(image: str) -> tuple[PageText, dict[str, int]]:
        answer = service.ask(
            settings.lines_model,
            questions.load("lines", settings.lines_question),
            [image],
            answers.LINES_SCHEMA,
            effort=settings.lines_effort,
            max_tokens=LONGEST_LINES,
        )
        return answers.page_text(answer.text, answer.complete), answer.usage

    def details() -> tuple[Details, dict[str, int]]:
        answer = service.ask(
            settings.details_model,
            questions.load("details", settings.details_question),
            images,
            answers.DETAILS_SCHEMA,
            effort=settings.details_effort,
            max_tokens=LONGEST_DETAILS,
        )
        return answers.details(answer.text), answer.usage

    def count(model: str, used: dict[str, int]) -> None:
        total = usage.setdefault(model, {"in": 0, "out": 0})
        for name, tokens in used.items():
            total[name] += tokens

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(images) + 1) as pool:
        waiting = pool.submit(details) if settings.details_model else None
        texts = []
        for text, used in pool.map(lines, images):
            texts.append(text)
            count(settings.lines_model, used)
        found = None
        if waiting:
            try:
                found, used = waiting.result()
                count(settings.details_model, used)
            except ReadError as error:
                log.warning("no details: %s", error)
    return Reading("ai", tuple(texts), found, usage={"seconds": round(time.monotonic() - started, 1), "tokens": usage})
