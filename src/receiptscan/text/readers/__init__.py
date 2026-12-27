"""The ways to read a receipt, one file each.

A reader is a module in this folder with

* ``Settings``: a frozen dataclass whose fields are made with ``settings.option``
* ``read(pages, settings, context)``: the text of every page, in the same order, and the details if it can
  find them. Raises ReadError if it cannot do its work.
* ``check(settings, context)``: for ``receiptscan doctor``, what is there; raises ReadError if something is missing

To add one, write the file and put its name in ``text.readers``. Nothing else has to change: settings and
documentation are found by name, as for the stages of the image processing.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, cast

from ..model import Page, Reading


@dataclass(frozen=True)
class Context:
    """What a reader may use besides the pages and its settings."""

    languages: str
    """The languages on the receipts as tesseract names them, for example ``dan+eng``."""


class Reader(Protocol):
    """The names a reader module must have."""

    Settings: type[Any]

    def read(self, pages: Sequence[Page], settings: Any, context: Context) -> Reading: ...

    def check(self, settings: Any, context: Context) -> str: ...


def names() -> list[str]:
    """All readers there are, in alphabetical order."""
    return sorted(module.name for module in pkgutil.iter_modules(__path__))


def load(name: str) -> Reader:
    """The reader with this name. Raises KeyError if there is none."""
    if name not in names():
        raise KeyError(name)
    return cast(Reader, importlib.import_module(f"{__name__}.{name}"))
