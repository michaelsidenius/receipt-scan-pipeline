"""Dates, times and amounts as shops print them.

A model is asked for the date exactly as it is printed, and the meaning is worked out here: "21 10 26" is the
21st of October for this file, always, while a model sometimes takes the first number for the year. Only where people
write the year first, "26/10/21" is that day; the currency of the receipt tells where it is from.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation

MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "jan",
            "feb fév fev",
            "mar mär mrz",
            "apr avr",
            "maj may mai",
            "jun juin",
            "jul juil",
            "aug aoû aou",
            "sep",
            "okt oct",
            "nov",
            "dec dez déc",
        ),
        start=1,
    )
    for name in names.split()
}
"""First letters of the months in Danish, English, German, French and their neighbours."""

NUMBERS = (
    r"(?<![\d.,])(?<!\d:)"  # Not inside a number or a time, but right after a word, as in "Date:31-12-2026".
    r"(?=(?P<a>\d{4}|\d{1,2})(?P<gap>[ ./-]{1,3})(?P<b>\d{1,2})[ ./-]{1,3}(?P<c>\d{4}|\d{2})(?![\d:]))"
)
NAMED = (
    r"(?<!\d)(?P<day>\d{1,2})(?:st|nd|rd|th|\.)?[ -]*(?P<month>[^\W\d_]{3,9})\.?[ ,'\u2019-]*(?P<year>\d{4}|\d{2})(?![\d:])"
)
AMOUNT = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[.,]\d{3})+|\d+)[.,]\d{2}(?!\d)")
WHOLE_AMOUNT = re.compile(r"(?<![\d.,])\d{1,3}(?:[., ]\d{3})+(?![.,]?\d)")
SPACED_AMOUNT = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+[.,]\d{2}(?!\d)")

WITHOUT_CENTS = frozenset(
    ["BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "UYI", "VND", "VUV", "XAF", "XOF", "XPF"]
)
"""Currencies that have no smaller unit (ISO 4217)."""

YEAR_FIRST = frozenset(["CNY", "HUF", "JPY", "KRW", "MNT", "SEK", "TWD"])
"""Currencies of countries whose short dates begin with the year, also with two digits (Unicode CLDR)."""


def _month(name: str) -> int | None:
    name = name.casefold()
    return MONTHS.get(name[:4]) or MONTHS.get(name[:3])


def _date(year: int, month: int | None, day: int) -> datetime.date | None:
    try:
        return datetime.date(year + 2000 if year < 100 else year, month or 0, day)
    except ValueError:
        return None


def _date_of_numbers(a: str, b: str, c: str, *, year_first: bool) -> datetime.date | None:
    """The date that three numbers mean; ``b`` is always the month. A year with four digits is one wherever it stands."""
    if len(c) <= 2 and (len(a) == 4 or (year_first and len(a) == 2)):
        return _date(int(a), int(b), int(c))
    return _date(int(c), int(b), int(a))


def dates(text: str, currency: str | None = None) -> Iterator[datetime.date]:
    """Every date in a text.

    The day comes first unless a year with four digits does, or the ``currency`` is one of ``YEAR_FIRST``.
    """
    for match in re.finditer(NUMBERS, text):
        found = _date_of_numbers(match["a"], match["b"], match["c"], year_first=currency in YEAR_FIRST)
        if found:
            yield found
    for match in re.finditer(NAMED, text):
        found = _date(int(match["year"]), _month(match["month"]), int(match["day"]))
        if found:
            yield found


def date(printed: str | None, currency: str | None = None) -> datetime.date | None:
    """The one date in a text. None if there is none, or if a character of it could not be read.

    ``currency``: see ``dates``.
    """
    if not printed or "?" in printed:
        return None
    return next(dates(printed, currency), None)


def time(printed: str | None) -> str | None:
    """HH:MM from 9:05, 18.45 or 12:07:29. None if there is no such time."""
    hours, minutes = r"(?<![\d.:])([01]?\d|2[0-3])", r"([0-5]\d)"
    # A dot also stands between the numbers of a date, so a colon is looked for first.
    for pattern in (rf"{hours}:{minutes}(?!\d)", rf"{hours}\.{minutes}(?!\d|\.\d)"):
        match = re.search(pattern, printed or "")
        if match:
            return f"{int(match[1]):02}:{match[2]}"
    return None


def amounts(text: str) -> set[Decimal]:
    """Every amount in a text, without its sign: 1.234,50 and 1,234.50 are the same.

    "1 234,50" can be one amount or a quantity and an amount, so it counts as both.
    """
    return {_amount(match) for kind in (AMOUNT, SPACED_AMOUNT) for match in kind.findall(text)}


def whole_amounts(text: str) -> set[int]:
    """Every amount in a text that is printed without decimals: 300, 1.960 or 1,234,567."""
    grouped = {int(re.sub(r"[., ]", "", match)) for match in WHOLE_AMOUNT.findall(text)}
    return grouped | {int(word) for word in text.split() if word.isascii() and word.isdigit()}


def _amount(printed: str) -> Decimal:
    return Decimal(re.sub(r"[., ]", "", printed[:-3]) + "." + printed[-2:])


def decimal(value: object, currency: str | None = None) -> Decimal | None:
    """A number from a model's answer, rounded to two places. None for anything that is no number.

    In a currency without cents, 6.640 on a receipt is six thousand, which a model copies as 6.640 or 6.64.
    """
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    try:
        if currency in WITHOUT_CENTS and value != int(value):
            value *= 1000
        return Decimal(value).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, OverflowError):  # NaN and Infinity have no whole part.
        return None
