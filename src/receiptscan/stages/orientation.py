"""Turns pages the right way up.

tesseract's own detection of the orientation is not reliable on receipts: little text, and
barcodes and logos that confuse it. So the page is read in several positions, and the one
that can be read best wins. A page turned wrongly is worse than one left alone, therefore it
is turned only if the difference is clear: in the average confidence, or in the number of clear
words. The second is needed for very faded pages, where the confidence is low in every position,
and for invoices with tables, where scraps of lines and letters are "read" with some confidence
in every position.

Hardly any receipt lies on its side, so these two positions are only tried if the page cannot be
read well in the other two.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial

from ..images import rotate
from ..model import Sheet, Side, Word
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Turning pages the right way up. Scores are tesseract's average confidence, 0-100."""

    min_words: int = option(6, "With fewer words than this a position scores 0.", minimum=1)
    turn_score: float = option(45, "A turned page must score at least this.", minimum=0, maximum=100)
    turn_margin: float = option(10, "And this much more than the page as it was.", minimum=0, maximum=100)
    turn_words: int = option(5, "Or it must show at least this many clear words,", minimum=1)
    turn_factor: float = option(2, "this many times as many as the page as it was, and score higher.", minimum=1)
    sideways_below: float = option(
        60, "Try the two sideways positions if the best score is below this,", minimum=0, maximum=100
    )
    sideways_share: float = option(
        0.25, "or if less than this part of the words is clear in both upright positions (0-1).", minimum=0, maximum=1
    )
    sideways_score: float = option(60, "A sideways position must score at least this.", minimum=0, maximum=100)
    sideways_words: int = option(5, "And show at least this many clear words.", minimum=0)
    word_confidence: float = option(60, "A clear word has at least this confidence.", minimum=0, maximum=100)


def score(words: list[Word], min_words: int) -> float:
    """How well a page can be read: the average confidence, 0 if there are too few words."""
    if len(words) < min_words:
        return 0.0
    return sum(word.confidence for word in words) / len(words)


def is_clear(word: Word, confidence: float) -> bool:
    """Whether a word was read well and holds at least three letters or digits in a row."""
    return word.confidence >= confidence and re.search(r"[^\W_]{3}", word.text) is not None


def clear_words(words: list[Word], confidence: float) -> int:
    """How many of the words are clear."""
    return sum(1 for word in words if is_clear(word, confidence))


def is_unclear(readings: Iterable[list[Word]], settings: Settings) -> bool:
    """Whether a page can be read so badly in these positions that it may lie on its side."""
    readings = list(readings)
    if max(score(words, settings.min_words) for words in readings) < settings.sideways_below:
        return True
    # A position without any words says nothing for the page.
    return all(
        clear_words(words, settings.word_confidence) < settings.sideways_share * len(words) for words in readings if words
    )


def choose(readings: dict[int, list[Word]], settings: Settings) -> tuple[int, dict[int, float]]:
    """The best position in degrees, and the score of each.

    ``readings`` holds the words for 0 and 180 degrees, and for 90 and 270 if these were tried.
    """
    scores = {degrees: score(words, settings.min_words) for degrees, words in readings.items()}
    clear = {degrees: clear_words(words, settings.word_confidence) for degrees, words in readings.items()}

    def beats(new: int, old: int, least_score: float) -> bool:
        """Whether one position is clearly better than another."""
        better_read = scores[new] >= least_score and scores[new] >= scores[old] + settings.turn_margin
        more_words = clear[new] >= max(settings.turn_words, settings.turn_factor * clear[old])
        return better_read or (more_words and scores[new] > scores[old])

    best = 180 if beats(180, 0, settings.turn_score) else 0
    for degrees in (90, 270):
        if degrees in scores and clear[degrees] >= settings.sideways_words and beats(degrees, best, settings.sideways_score):
            best = degrees
    return best, scores


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    sides = sheet.kept()
    if not sides:
        return
    # tesseract is a program of its own, so several positions can be read at the same time.
    with ThreadPoolExecutor(max_workers=2 * len(sides)) as pool:

        def read(side: Side, degrees: int) -> list[Word]:
            return context.read_words(rotate(side.image, degrees), sheet.dpi)

        def read_all(tasks: list[tuple[int, int]]) -> None:
            for (index, degrees), words in zip(tasks, pool.map(lambda task: read(sides[task[0]], task[1]), tasks)):
                readings[index][degrees] = words

        readings: list[dict[int, list[Word]]] = [{} for _ in sides]
        read_all([(index, degrees) for index in range(len(sides)) for degrees in (0, 180)])
        unclear = [index for index, reading in enumerate(readings) if is_unclear(reading.values(), settings)]
        read_all([(index, degrees) for index in unclear for degrees in (90, 270)])

    for side, reading in zip(sides, readings):
        turn, scores = choose(reading, settings)
        side.words = reading[turn]
        side.notes["turned"] = turn
        side.notes["scores"] = {degrees: round(value) for degrees, value in sorted(scores.items())}
        side.notes["clear_words"] = clear_words(side.words, settings.word_confidence)
        if turn:
            side.reshape(partial(rotate, degrees=turn))
