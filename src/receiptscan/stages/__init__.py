"""The steps of the image processing, one file each.

A stage is a module in this folder with

* ``Settings``: a frozen dataclass whose fields are made with ``settings.option``
* ``run(sheet, settings, context)``: changes the sheet and records what it did in ``side.notes``

To add one, write the file and put its name in ``pipeline.stages`` in a profile or in the
configuration. Nothing else has to change: settings and documentation are found by name.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any, Protocol, cast

from ..model import Pixels, Sheet, Word


@dataclass(frozen=True)
class Context:
    """What a stage may use besides the sheet and its settings."""

    read_words: Callable[[Pixels, int], list[Word]]
    """Text recognition of an image at a resolution."""


class Stage(Protocol):
    """The two names a stage module must have."""

    Settings: type[Any]

    def run(self, sheet: Sheet, settings: Any, context: Context) -> None: ...


def names() -> list[str]:
    """All stages there are, in alphabetical order."""
    return sorted(module.name for module in pkgutil.iter_modules(__path__))


def load(name: str) -> Stage:
    """The stage with this name. Raises KeyError if there is none."""
    if name not in names():
        raise KeyError(name)
    module: ModuleType = importlib.import_module(f"{__name__}.{name}")
    return cast(Stage, module)
