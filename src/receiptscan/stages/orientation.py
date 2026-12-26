"""Turns pages the right way up.

tesseract's own detection of the orientation is not reliable on receipts: little text, and
barcodes and logos that confuse it. So the page is read in several positions, and the one
that can be read best wins. A page turned wrongly is worse than one left alone, therefore it
is turned only if the difference is clear: in the average confidence, or, because that is low
in every position on very faded pages, in the number of clear words.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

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
        60, "Try the two sideways positions if the best score is below this.", minimum=0, maximum=100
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


def choose(readings: dict[int, list[Word]], settings: Settings) -> tuple[int, dict[int, float]]:
    """The best position in degrees, and the score of each.

    ``readings`` holds the words for 0 and 180 degrees, and for 90 and 270 if these were tried.
    """
    scores = {degrees: score(words, settings.min_words) for degrees, words in readings.items()}
    clear = {degrees: clear_words(words, settings.word_confidence) for degrees, words in readings.items()}
    best = 0
    better_read = scores[180] >= settings.turn_score and scores[180] >= scores[0] + settings.turn_margin
    more_words = clear[180] >= max(settings.turn_words, settings.turn_factor * clear[0]) and scores[180] > scores[0]
    if better_read or more_words:
        best = 180
    for degrees in (90, 270):
        if (
            degrees in scores
            and scores[degrees] >= settings.sideways_score
            and scores[degrees] >= scores[best] + settings.turn_margin
            and clear[degrees] >= settings.sideways_words
        ):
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
        unclear = [
            index
            for index, reading in enumerate(readings)
            if max(score(words, settings.min_words) for words in reading.values()) < settings.sideways_below
        ]
        read_all([(index, degrees) for index in unclear for degrees in (90, 270)])

    for side, reading in zip(sides, readings):
        turn, scores = choose(reading, settings)
        side.words = reading[turn]
        side.notes["turned"] = turn
        side.notes["scores"] = {degrees: round(value) for degrees, value in sorted(scores.items())}
        side.notes["clear_words"] = clear_words(side.words, settings.word_confidence)
        if turn:
            side.image = np.ascontiguousarray(rotate(side.image, turn))
