"""Text recognition with tesseract: words, how sure it is of them, and where they stand."""

from __future__ import annotations

import io
import os
import subprocess

from PIL import Image

from .model import Pixels, Word

TIMEOUT_SECONDS = 180


class OcrError(RuntimeError):
    """tesseract is missing or failed."""


def read_words(image: Pixels, languages: str, dpi: int) -> list[Word]:
    """The words on the image, as it is turned now.

    ``languages`` as tesseract wants them, for example ``dan+eng``.
    Raises OcrError if tesseract cannot do it.
    """
    buffer = io.BytesIO()
    Image.fromarray(image).convert("L").save(buffer, "PNG", compress_level=1)
    command = ["tesseract", "stdin", "stdout", "--dpi", str(dpi), "-l", languages, "--psm", "4", "tsv"]
    # One thread each: several run side by side.
    environment = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    try:
        done = subprocess.run(
            command, input=buffer.getvalue(), capture_output=True, env=environment, timeout=TIMEOUT_SECONDS, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OcrError(f"tesseract: {error}") from error
    if done.returncode:
        message = done.stderr.decode(errors="replace").strip().splitlines()
        raise OcrError(f"tesseract: {message[-1] if message else done.returncode}")
    return parse_tsv(done.stdout.decode(errors="replace"))


def missing_languages(wanted: str) -> list[str]:
    """Which of the languages, for example ``dan+eng``, are not installed. Raises OcrError without tesseract."""
    try:
        done = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OcrError(f"tesseract: {error}") from error
    return [name for name in wanted.split("+") if name not in done.stdout.split()]


def parse_tsv(table: str) -> list[Word]:
    """Words from tesseract's table; empty ones and those without a confidence are left out."""
    words = []
    for line in table.splitlines()[1:]:
        columns = line.split("\t")
        if len(columns) < 12 or not columns[11].strip():
            continue
        try:
            confidence = float(columns[10])
            left, top, width, height = (int(value) for value in columns[6:10])
        except ValueError:
            continue
        if confidence >= 0:
            words.append(Word(columns[11].strip(), confidence, left, top, left + width, top + height))
    return words
