"""Cuts away the white around the print and adds an even margin."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from operator import itemgetter

from ..images import border, ink_box
from ..model import Sheet
from ..settings import option
from . import Context


@dataclass(frozen=True)
class Settings:
    """Cutting away the white around the print."""

    margin_mm: float = option(1.7, "White margin around the finished page.", minimum=0, maximum=50)
    print_below: float = option(0.85, "What is darker than this (0-1) in any colour counts as print.", minimum=0, maximum=1)
    min_size_mm: float = option(12.7, "Never cut a page smaller than this; leave it whole instead.", minimum=1)


def run(sheet: Sheet, settings: Settings, context: Context) -> None:
    """See the text at the top of this file."""
    smallest = sheet.px(settings.min_size_mm)
    for side in sheet.kept():
        box = ink_box(side.image.min(2) < settings.print_below * 255)
        if box and all(part.stop - part.start >= smallest for part in box):
            side.reshape(itemgetter(box))
        if settings.margin_mm:
            side.reshape(partial(border, width=sheet.px(settings.margin_mm)))
        side.outside = None
