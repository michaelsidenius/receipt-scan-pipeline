"""What the parts of the text recognition pass to each other."""

from __future__ import annotations

import dataclasses
import datetime
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..model import Pixels
from . import layout


class ReadError(RuntimeError):
    """A reader could not do its work; the message says why. Another one may be tried."""


@dataclass(frozen=True)
class Page:
    """One side of a receipt, the right way up."""

    image: Pixels
    """Cleaned for people and for programs that expect black on white."""
    natural: Pixels
    """The same with the tones of the scanner: faint traces of print are still there."""
    dpi: int
    original: Pixels | None = None
    """What the paper really looks like, in the same position, if somebody may want to see it. Readers do not need it."""


Box = tuple[float, float, float, float]
"""Left, top, right and bottom as parts (0-1) of the width and height of the page."""


@dataclass(frozen=True)
class Span:
    """A piece of text in one line: a word, a line, or one column of a line."""

    text: str
    box: Box


@dataclass(frozen=True)
class PageText:
    """The text of one page."""

    spans: tuple[Span, ...]
    complete: bool = True
    """False if the reader stopped before the end of the page."""

    def lines(self) -> list[list[Span]]:
        """The spans as printed lines, from top to bottom, each from left to right."""
        return layout.lines(self.spans, lambda span: span.box)

    def text(self) -> str:
        """The printed lines as plain text."""
        return "\n".join("  ".join(span.text for span in line) for line in self.lines())


@dataclass(frozen=True)
class Item:
    """One line that adds to the total; a discount is negative."""

    text: str
    amount: Decimal | None


@dataclass(frozen=True)
class Details:
    """What the receipt says. None = not printed or not readable."""

    merchant: str | None = None
    date: datetime.date | None = None
    date_printed: str | None = None
    """The date as it stands on the paper."""
    time: str | None = None
    """HH:MM"""
    currency: str | None = None
    """ISO code, for example DKK."""
    items: tuple[Item, ...] = ()
    total: Decimal | None = None
    vat: Decimal | None = None
    """The tax that is included in the total."""


@dataclass(frozen=True)
class Doubt:
    """A detail that should be looked at by a person."""

    detail: str
    """Name of a field of Details."""
    reason: str
    """One of the REASONS in ``checks``."""


@dataclass(frozen=True)
class Reading:
    """Everything read from one receipt."""

    reader: str
    """Name of the reader that did it."""
    pages: tuple[PageText, ...]
    details: Details | None = None
    """None if the reader delivers text only."""
    doubts: tuple[Doubt, ...] = ()
    usage: Mapping[str, Any] = field(default_factory=dict)
    """What it took, for example the tokens of each model."""

    def as_data(self) -> dict[str, Any]:
        """For a JSON file. Amounts are texts, so that no digit changes on the way."""
        details = None
        if self.details:
            details = dataclasses.asdict(self.details)
            details["date"] = self.details.date.isoformat() if self.details.date else None
            details["total"], details["vat"] = _plain(self.details.total), _plain(self.details.vat)
            details["items"] = [{"text": item.text, "amount": _plain(item.amount)} for item in self.details.items]
        return {
            "reader": self.reader,
            "details": details,
            "doubts": [dataclasses.asdict(doubt) for doubt in self.doubts],
            "pages": [
                {
                    "complete": page.complete,
                    "text": page.text(),
                    "spans": [{"text": span.text, "box": [round(value, 4) for value in span.box]} for span in page.spans],
                }
                for page in self.pages
            ],
            "usage": dict(self.usage),
        }

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> Reading:
        """The opposite of ``as_data``. Raises ReadError if the data is something else."""
        try:
            found = data["details"]
            details = None
            if found is not None:
                items = tuple(Item(str(item["text"]), _amount(item["amount"])) for item in found["items"])
                date = datetime.date.fromisoformat(found["date"]) if found["date"] else None
                amounts = {"total": _amount(found["total"]), "vat": _amount(found["vat"])}
                details = Details(**{**found, "items": items, "date": date, **amounts})
            pages = tuple(
                PageText(tuple(Span(span["text"], tuple(span["box"])) for span in page["spans"]), page["complete"])
                for page in data["pages"]
            )
            doubts = tuple(Doubt(**doubt) for doubt in data["doubts"])
            return cls(data["reader"], pages, details, doubts, data["usage"])
        except (KeyError, TypeError, ValueError, ArithmeticError) as error:
            raise ReadError(f"this is not a saved reading: {type(error).__name__}: {error}") from error


def _amount(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)


def _plain(amount: Decimal | None) -> str | None:
    return None if amount is None else f"{amount:.2f}"
