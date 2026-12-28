"""Printed words that change what the amounts of a receipt mean.

A card slip for goods that were taken back looks like one for a purchase, except for the word "RETUR" where "KØB"
stands otherwise. And a tip is in the amount that was paid, but neither among the items nor in the tax. Models miss
both now and then, while the words are easy to find in the text.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal

from . import values
from .model import Details, Item, PageText, Span


def _lines(pages: Iterable[PageText]) -> Iterator[list[Span]]:
    for page in pages:
        yield from page.lines()


def is_refund(pages: Iterable[PageText], words: Sequence[str]) -> bool:
    """Whether one of the words stands alone, on a line without any number.

    With a number it is something else: "RETUR 12,00" for bottles, or "Retur DKK: 0" for the change.
    """
    wanted = {word.casefold() for word in words}
    for line in _lines(pages):
        alone = any(span.text.strip(" *:.-").casefold() in wanted for span in line)
        if alone and not any(character.isdigit() for span in line for character in span.text):
            return True
    return False


def tip(pages: Iterable[PageText], words: Sequence[str]) -> Decimal:
    """The tip that was added on the receipt; 0 if there is none."""
    if not words:
        return Decimal(0)
    pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, words))})\b", re.IGNORECASE)
    for line in _lines(pages):
        text = "  ".join(span.text for span in line)
        found = values.amounts(text) if pattern.search(text) else set()
        if len(found) == 1:
            return found.pop()
    return Decimal(0)


def as_refund(details: Details) -> Details:
    """The details with the amounts below zero, because the money went back to the customer."""
    if details.total is None or details.total <= 0:
        return details

    def back(amount: Decimal | None) -> Decimal | None:
        return None if amount is None else -amount

    items = tuple(Item(item.text, back(item.amount)) for item in details.items)
    return dataclasses.replace(details, total=back(details.total), vat=back(details.vat), items=items)
