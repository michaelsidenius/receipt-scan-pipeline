"""Turns the JSON that a model wrote into text and details.

Nothing in an answer is taken for granted, although the service is asked to keep to a schema: a model can stop
in the middle, or write the same few characters until it reaches its limit. What is good is used.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any

from . import values
from .model import Details, Item, PageText, ReadError, Span

GRID = 1000
"""Positions are numbers from 0 to this, across and down the image."""

LINES_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["lines"],
    "properties": {
        "lines": {
            "type": "array",
            "maxItems": 300,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["bbox_2d", "text"],
                "properties": {
                    "bbox_2d": {
                        "type": "array",
                        "minItems": 4,
                        "maxItems": 4,
                        "items": {"type": "integer", "minimum": 0, "maximum": GRID},
                    },
                    # Models sometimes repeat a character without end; this stops them.
                    "text": {"type": "string", "maxLength": 100},
                },
            },
        }
    },
}
"""``bbox_2d`` is the name that vision models were trained with."""

_TEXT, _NUMBER = {"type": ["string", "null"]}, {"type": ["number", "null"]}
DETAILS_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["merchant", "date_printed", "time", "currency", "items", "total", "vat"],
    "properties": {
        "merchant": _TEXT,
        "date_printed": _TEXT,
        "time": _TEXT,
        "currency": _TEXT,
        "items": {
            "type": "array",
            "maxItems": 200,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "amount"],
                "properties": {"text": {"type": "string", "maxLength": 200}, "amount": _NUMBER},
            },
        },
        "total": _NUMBER,
        "vat": _NUMBER,
    },
}

REPEATED = re.compile(r"(\S{1,8}?|(?:\S ){1,4}?)\1{11,}")


def _objects(text: str) -> Iterator[dict[str, Any]]:
    """Every complete object in a list that may have been cut off."""
    decoder = json.JSONDecoder()
    position = text.find("[")
    while (position := text.find("{", position)) >= 0:
        try:
            found, position = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            return
        if isinstance(found, dict):
            yield found


def _box(value: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(value, list) or len(value) != 4 or not all(isinstance(number, (int, float)) for number in value):
        return None
    left, top, right, bottom = (min(1.0, max(0.0, number / GRID)) for number in value)
    return (left, top, right, bottom) if right > left and bottom > top else None


def _one_line(text: str) -> str:
    """Without line breaks and control characters, and without endless repetitions."""
    text = "".join(character if character.isprintable() else " " for character in text)
    return REPEATED.sub(lambda match: match[1] * 3, text).strip()


def page_text(answer: str, complete: bool) -> PageText:
    """The spans in an answer to the question for lines. Raises ReadError if there is no list at all."""
    if "[" not in answer:
        raise ReadError("the model did not answer with a list of lines")
    spans = []
    for entry in _objects(answer):
        box, text = _box(entry.get("bbox_2d")), entry.get("text")
        if box and isinstance(text, str) and _one_line(text):
            spans.append(Span(_one_line(text), box))
    return PageText(tuple(spans), complete)


def _text_or_none(value: Any) -> str | None:
    return (_one_line(value) or None) if isinstance(value, str) else None


def details(answer: str) -> Details:
    """The details in an answer to the question for them. Raises ReadError if it is not one object."""
    try:
        # Decimal keeps the digits as they are; the fence is an old habit of models.
        data = json.loads(re.sub(r"^\s*```(?:json)?|```\s*$", "", answer), parse_float=Decimal)
    except ValueError as error:
        raise ReadError("the model's answer with the details is damaged") from error
    if not isinstance(data, dict):
        raise ReadError("the model did not answer with details")
    currency = _text_or_none(data.get("currency"))
    currency = currency.upper() if currency and re.fullmatch(r"[A-Za-z]{3}", currency) else None
    listed = data.get("items")
    items = tuple(
        Item(_text_or_none(entry.get("text")) or "", values.decimal(entry.get("amount"), currency))
        for entry in (listed if isinstance(listed, list) else [])
        if isinstance(entry, dict)
    )
    printed = _text_or_none(data.get("date_printed"))
    return Details(
        merchant=_text_or_none(data.get("merchant")),
        date=values.date(printed, currency),
        date_printed=printed,
        time=values.time(_text_or_none(data.get("time"))),
        currency=currency,
        items=items,
        total=values.decimal(data.get("total"), currency),
        vat=values.decimal(data.get("vat"), currency),
    )
