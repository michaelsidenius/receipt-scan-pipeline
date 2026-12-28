"""Puts the front of the receipt first.

The scanner delivers the sides in the order it reads them, so a receipt that was fed the
other way up starts with its back. Fronts carry amounts, backs do not. If amounts do not
decide it, digits do: fronts are full of them, and backs repeat the few they have. Needs the stage ``orientation``
before it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..model import Sheet, Word
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Putting the front first."""

    amounts_more: int = option(2, "The second side goes first if it has this many amounts more.", minimum=1)
    digits_min: int = option(12, "With equal amounts it goes first if it has at least this many digits,", minimum=1)
    digits_factor: float = option(4, "and this many times as many as the first side.", minimum=1)


AMOUNT = re.compile(r"[^0-9]?-?[0-9.]*[0-9][.,][0-9][0-9][^0-9]?")


def amounts(words: list[Word]) -> int:
    """How many words look like an amount of money: 1.234,50 or 12.95-."""
    return sum(1 for word in words if AMOUNT.fullmatch(word.text))


def digits(words: list[Word]) -> int:
    """Digits in different words without letters.

    Names of paper types such as KT55PF do not count, and a telephone number that the back shows over and over counts once.
    """
    different = {word.text for word in words if not any(character.isalpha() for character in word.text)}
    return sum(character.isdigit() for text in different for character in text)


def second_is_front(first: list[Word], second: list[Word], settings: Settings) -> bool:
    """Whether the words on the second side look more like the front of a receipt."""
    a, b = amounts(first), amounts(second)
    # A card slip has a single amount; that is enough if the other side has none.
    if b >= a + settings.amounts_more or (a == 0 and b >= 1):
        return True
    if a != b:
        return False
    a, b = digits(first), digits(second)
    return b >= settings.digits_min and b >= a * settings.digits_factor


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    if len(sheet.sides) != 2 or len(sheet.kept()) != 2:
        return
    first, second = sheet.sides
    for side in sheet.sides:
        side.notes["amounts"], side.notes["digits"] = amounts(side.words), digits(side.words)
    if second_is_front(first.words, second.words, settings):
        sheet.sides = [second, first]
        second.notes["moved_first"] = True
