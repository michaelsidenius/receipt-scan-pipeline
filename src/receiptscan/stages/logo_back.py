"""Leaves out backs that show nothing but the shop's coloured logos.

All of this must be true: hardly any different words, plenty of print in the logo's colour,
practically no other print (so a back with handwriting or black text stays), and another side
of the sheet that can be read. Needs the stage ``orientation`` before it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..images import shrink
from ..model import Pixels, Sheet
from ..settings import option
from . import Context
from .orientation import clear_words, is_clear


@dataclass(frozen=True)
class Settings:
    """Leaving out backs with nothing but logos. Red is the only colour it knows."""

    max_words: int = option(5, "At most this many different clear words: those in the logos.", minimum=0)
    front_words: int = option(10, "The other side has at least this many clear words.", minimum=0)
    red_percent: float = option(5, "At least this part of the page is red.", minimum=0, maximum=100)
    other_percent: float = option(0.3, "At most this part of the page has other print.", minimum=0, maximum=100)
    word_confidence: float = option(60, "A clear word has at least this confidence.", minimum=0, maximum=100)
    ignore_border: float = option(0.04, "This part of the page along each edge is not looked at.", minimum=0, maximum=0.4)


def cover(image: Pixels, ignore_border: float) -> tuple[float, float]:
    """Percent of the page that is red, and that has other print."""
    height, width = image.shape[:2]
    top, left = round(height * ignore_border), round(width * ignore_border)
    inner = shrink(image[top : height - top, left : width - left], 2).astype(np.float32) / 255
    red, green, blue = inner[:, :, 0], inner[:, :, 1], inner[:, :, 2]
    is_red = (red > green + 0.18) & (red > blue + 0.05)
    is_other = (inner.mean(2) < 0.7) & ~is_red
    return 100 * float(is_red.mean()), 100 * float(is_other.mean())


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    sides = sheet.kept()
    if len(sides) != 2:
        return
    for side, other in ((sides[1], sides[0]), (sides[0], sides[1])):
        # The same logo again and again is still one logo.
        words = {word.text.casefold() for word in side.words if is_clear(word, settings.word_confidence)}
        if len(words) > settings.max_words or clear_words(other.words, settings.word_confidence) < settings.front_words:
            continue
        red, rest = cover(side.image, settings.ignore_border)
        side.notes["red_percent"], side.notes["other_percent"] = round(red, 1), round(rest, 2)
        if red >= settings.red_percent and rest <= settings.other_percent:
            side.dropped = f"only logos ({red:.0f} % red)"
            return
