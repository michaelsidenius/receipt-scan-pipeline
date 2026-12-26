"""Checks whether everything the program needs is there."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

from .settings import Config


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
        done = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"languages: {error}"
    missing = [name for name in wanted.split("+") if name not in done.stdout.split()]
    if missing:
        return False, f"languages: {', '.join(missing)} missing for tesseract"
    return True, f"languages: {wanted}"


def check(config: Config) -> Iterator[tuple[bool, str]]:
    """One result after the other: whether it is all right, and what was looked at."""
    yield bool(config.profile), f"profile: {config.profile or 'none chosen; see receiptscan config profiles'}"
    yield _program(config.capture.command[0], "scanning")
    if config.capture.command[0] == "p208-sane-run" and len(config.capture.command) > 1:
        yield _program(config.capture.command[1], "scanning")
    if "orientation" in config.processing.stages:
        yield _program("tesseract", "text recognition")
        yield _languages(config.processing.languages)
    for name in ("work", "output", "archive", "events"):
        yield _folder(name, getattr(config.folders, name))
