"""Gives PDF files that were delivered before the names that the settings ask for now.

Every PDF carries the id of its scan as its title, whatever the file is called, and the archive has the text and the
details that were read from it. So nothing is read again.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

import pikepdf

from . import job as jobs
from . import naming
from .delivery import rename as give_name
from .settings import Config, ConfigError
from .text import recognise
from .text.model import ReadError, Reading


def scan_of(path: Path) -> str:
    """The id of the scan that a PDF was made from. Raises ReadError if it does not say."""
    try:
        with pikepdf.open(path) as document:
            title = str(document.docinfo["/Title"])
    except (pikepdf.PdfError, KeyError) as error:
        raise ReadError(f"{path}: {error}") from error
    if not re.fullmatch(r"\d{8}_\d{6}(_\d+)?", title):
        raise ReadError(f"{path}: not a PDF of a scan")
    return title


def saved_reading(scan: str, config: Config) -> Reading:
    """What was read from a scan, examined with the settings of today. Raises ReadError or OSError."""
    path = config.folders.archive / f"receipt_{scan}.text.json"
    try:
        reading = Reading.from_data(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError as error:
        raise ReadError(f"scan {scan}: no text of it in {config.folders.archive}") from error
    except ValueError as error:
        raise ReadError(f"{path}: {error}") from error
    scanned = jobs.time_of(scan) or datetime.datetime.now()
    return recognise.examine(reading, config, scanned.date())


def rename(path: Path, config: Config, dry_run: bool = False) -> Path:
    """Renames one PDF in its folder and returns its new path; the same path if the name is right already.

    With ``dry_run`` nothing is changed. Raises ReadError or OSError.
    """
    if config.folders.archive == Path():
        raise ConfigError("folders.archive is empty: nobody knows what stands on the receipts")
    scan = scan_of(path)
    name = naming.file_name(config.pdf, scan, saved_reading(scan, config))
    if re.fullmatch(rf"{re.escape(name)}(_\d+)?", path.stem):
        return path
    target = path.with_name(f"{name}.pdf")
    return target if dry_run else give_name(path, target)
