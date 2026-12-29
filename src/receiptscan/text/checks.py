"""Finds the details that a person should look at.

A model that cannot read a number often writes one that looks right. So the total and the date only count as
certain if something else says the same: the text, read separately, or the arithmetic of the receipt.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable, Sequence
from decimal import Decimal

from . import values
from .model import Details, Doubt, PageText

MISSING = "missing"
NOT_IN_TEXT = "not in the text"
DOES_NOT_ADD_UP = "items and total do not add up"
NO_SUCH_RATE = "does not fit a tax rate"
IN_THE_FUTURE = "in the future"
TOO_OLD = "too old"
REASONS = (MISSING, NOT_IN_TEXT, DOES_NOT_ADD_UP, NO_SUCH_RATE, IN_THE_FUTURE, TOO_OLD)

CENT = Decimal("0.01")
NEAR = Decimal("0.05")
"""A tax this close to that of a rate (as a part of it), but not equal, was misread."""


def adds_up(details: Details, tip: Decimal = Decimal(0)) -> bool | None:
    """Whether the items make the total, with or without the tax and the tip. None = cannot be said.

    Till receipts have prices with tax, invoices often prices without it and add the tax at the end.
    """
    amounts = [item.amount for item in details.items]
    if details.total is None or not amounts or None in amounts:
        return None
    missing = details.total - sum((amount for amount in amounts if amount is not None), Decimal(0))
    return any(abs(missing - extra) <= CENT for extra in (Decimal(0), tip, details.vat) if extra is not None)


def tax_fits(details: Details, rates: Iterable[float], tip: Decimal = Decimal(0)) -> bool | None:
    """True = the tax is exactly that of a rate, False = it cannot be right, None = cannot be said.

    A receipt with several rates has a tax in between, which proves nothing. There is no tax on a tip.
    """
    if not details.total or details.vat is None:
        return None
    sign = -1 if details.total < 0 else 1  # A refund has both below zero.
    taxed, vat = sign * details.total - tip, sign * details.vat
    expected = [taxed * Decimal(str(rate)) / (100 + Decimal(str(rate))) for rate in rates]
    if not expected:
        return None
    # Two cents, because some tills round every line.
    if any(abs(vat - tax) <= 2 * CENT for tax in expected):
        return True
    if vat < 0 or vat > max(expected) or any(abs(vat - tax) <= NEAR * tax for tax in expected):
        return False
    return None


def check(
    details: Details,
    pages: Sequence[PageText],
    today: datetime.date,
    tax_rates: Sequence[float],
    max_age_years: int,
    *,
    tip: Decimal = Decimal(0),
) -> tuple[Doubt, ...]:
    """The doubts about a receipt that was scanned on the day ``today``."""
    text = "\n".join(page.text() for page in pages)
    if details.total is None and details.date is None and not values.amounts(text):
        return ()  # Not a receipt, but for example a leaflet or a ticket: nothing is missing.
    doubts = []
    sum_right, tax_right = adds_up(details, tip), tax_fits(details, tax_rates, tip)

    if details.total is None:
        doubts.append(Doubt("total", MISSING))
    elif not _stands_in(details.total, text) and not (sum_right and len(details.items) > 1):
        # Several amounts that make the total prove it. A single one is the same number, copied twice.
        doubts.append(Doubt("total", NOT_IN_TEXT))
    if sum_right is False:
        doubts.append(Doubt("items", DOES_NOT_ADD_UP))
    if tax_right is False:
        doubts.append(Doubt("vat", NO_SUCH_RATE))

    if details.date is None:
        doubts.append(Doubt("date", MISSING))
    elif details.date > today:
        doubts.append(Doubt("date", IN_THE_FUTURE))
    elif details.date.year < today.year - max_age_years:
        doubts.append(Doubt("date", TOO_OLD))
    elif details.date not in set(values.dates(text, details.currency)):
        doubts.append(Doubt("date", NOT_IN_TEXT))
    return tuple(doubts)


def _stands_in(amount: Decimal, text: str) -> bool:
    """Whether the text has this amount, with decimals or, like a cash machine's 300 EUR, without."""
    return abs(amount) in values.amounts(text) or abs(amount) in values.whole_amounts(text)
