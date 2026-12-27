"""The questions for the models. Each is a text file, so that it can be changed without touching the program."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from .model import ReadError


def load(name: str, file: Path = Path()) -> str:
    """The question ``name`` of the program, or the one in ``file`` if there is one. Raises ReadError."""
    if file == Path():
        return (resources.files("receiptscan.text") / "prompts" / f"{name}.txt").read_text(encoding="utf-8")
    try:
        return file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ReadError(f"cannot read the question in {file}: {error}") from error
