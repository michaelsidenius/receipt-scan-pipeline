"""The untouched scans: keeps them when they come, and finds them again.

A scan is some images, receipt_<id>_page_001.jpg and so on, and a description, receipt_<id>.json. What was read from it is
beside them, receipt_<id>.text.json.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from PIL import Image

from . import job as jobs
from . import pipeline
from .delivery import write_complete
from .images import as_jpeg, as_png
from .job import Job
from .settings import Config

log = logging.getLogger("receiptscan")

USUAL_DPI = 300
"""For scans without a description."""


def keep(folder: Path, job: Job, config: Config) -> None:
    """Keeps the untouched scan, small but as good as it was. Without the filling below the paper."""
    place = config.folders.archive
    if place == Path():
        return
    lossless = config.archive.format == "png"
    names = []
    for page in job.pages:
        picture = Image.fromarray(pipeline.read_image(folder / page))
        data = as_png(picture, job.dpi) if lossless else as_jpeg(picture, config.archive.jpeg_quality, job.dpi)
        name = f"receipt_{job.id}_{Path(page).stem}.{'png' if lossless else 'jpg'}"
        write_complete(data, place / name, replace=True)
        names.append(name)
    # Written last: a description means that all pages are there.
    write_complete(description(job, names), place / f"receipt_{job.id}.json", replace=True)


def try_to_keep(folder: Path, job: Job, config: Config) -> None:
    """Like ``keep``; a failure is only logged."""
    try:
        keep(folder, job, config)
    except OSError as error:
        log.warning("scan %s is not in the archive: %s", job.id, error)


def description(job: Job, pages: Iterable[str]) -> bytes:
    """scan.json for the archive, where the pages have other names."""
    return (json.dumps({**dataclasses.asdict(job), "pages": list(pages)}, indent=2) + "\n").encode()


def find(wanted: Sequence[str], config: Config, dpi: int = USUAL_DPI) -> list[Job]:
    """Scans in the archive, with or without a description; all of them if none is named.

    ``dpi`` is for scans without a description. Raises JobError for an unknown id.
    """
    folder = config.folders.archive
    found: dict[str, list[str]] = {}
    for page in sorted(folder.glob("receipt_*_page_*.*")):
        match = re.fullmatch(r"receipt_(.+)_page_\d+\.(?:jpg|png)", page.name)
        if match:
            found.setdefault(match[1], []).append(page.name)
    result = []
    for name in wanted or sorted(found):
        if name not in found:
            raise jobs.JobError(f"{folder}: there is no scan {name}")
        path = folder / f"receipt_{name}.json"
        if path.exists():
            result.append(jobs.read_description(path))
        else:
            result.append(Job(name, tuple(found[name]), dpi, config.capture.duplex, config.profile))
    return result
