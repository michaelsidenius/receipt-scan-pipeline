"""Checks whether everything the program needs is there."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

from . import mend, ocr
from .settings import Config
from .text import readers
from .text.model import ReadError


def _program(name: str, why: str) -> tuple[bool, str]:
    place = shutil.which(name)
    return bool(place), f"{name}: {place or 'not found'} ({why})"


def _folder(name: str, path: Path) -> tuple[bool, str]:
    if path == Path():
        return True, f"folders.{name}: not used"
    if not path.is_dir():
        return False, f"folders.{name}: {path} is not there"
    if not os.access(path, os.W_OK | os.X_OK):
        return False, f"folders.{name}: {path} is not writable for this user"
    return True, f"folders.{name}: {path}"


def _languages(wanted: str) -> tuple[bool, str]:
    try:
        missing = ocr.missing_languages(wanted)
    except ocr.OcrError as error:
        return False, f"languages: {error}"
    if missing:
        return False, f"languages: {', '.join(missing)} missing for tesseract"
    return True, f"languages: {wanted}"


def _reader(name: str, config: Config) -> tuple[bool, str]:
    try:
        found = readers.load(name).check(config.readers[name], readers.Context(config.processing.languages))
    except ReadError as error:
        return False, f"text by {name}: {error}"
    return True, f"text by {name}: {found}"


def _mend(config: Config) -> tuple[bool, str]:
    try:
        return True, f"harm by the cleaning: {mend.check(config)}"
    except ReadError as error:
        return False, f"harm by the cleaning: {error}"


def check(config: Config) -> Iterator[tuple[bool, str]]:
    """One result after the other: whether it is all right, and what was looked at."""
    yield bool(config.profile), f"profile: {config.profile or 'none chosen; see receiptscan config profiles'}"
    yield _program(config.capture.command[0], "scanning")
    if config.capture.command[0] == "p208-sane-run" and len(config.capture.command) > 1:
        yield _program(config.capture.command[1], "scanning")
    if "orientation" in config.processing.stages:
        yield _program("tesseract", "text recognition")
        yield _languages(config.processing.languages)
    for name in config.text.readers:
        yield _reader(name, config)
    if config.mend.enabled:
        yield _mend(config)
    if config.desktop.player:
        yield _program(config.desktop.player[0], "sounds")
    for name in ("work", "output", "archive", "events"):
        yield _folder(name, getattr(config.folders, name))
