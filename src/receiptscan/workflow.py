"""The whole way of a receipt: read the paper, process it, deliver it.

Reading takes some seconds and holds the scanner; the image work follows in a process of its
own, so that the next receipt can be fed at once.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import logging
import os
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
from PIL import Image

from . import job as jobs
from . import mend, naming, pdf, pipeline
from .capture import capture
from .delivery import write_complete
from .events import PREVIEW, Event, clear_fine_request, fine_requested, send
from .images import as_jpeg, as_png, shrink
from .job import Job
from .model import Pixels, Sheet
from .settings import Config
from .text import layer, recognise
from .text.model import Page, Reading

log = logging.getLogger("receiptscan")

PRINT_TONE = 0.7
"""Print is darker than the paper around it by this factor at least."""
PRINT_MM2 = 3.0
"""This much of it is more than a crease or a speck: about one word."""
ASK_ABOUT = ("total", "date")
"""The person at the scanner is asked to look at these details if they are doubtful."""


def scan(config: Config) -> Path | None:
    """Reads the paper into a new job folder. None = nothing was scanned, or the scan was cancelled (the reason is logged).

    What came of a cancelled scan goes to the archive, in case the paper had been through already.

    Raises OSError if a folder or the scan program is missing.
    """
    events = config.folders.events
    fine = fine_requested(events, config.capture.fine_minutes)
    dpi = config.capture.fine_dpi if fine else config.capture.dpi
    device = os.environ.get("SCANBD_DEVICE") or config.capture.device
    folder = jobs.create_folder(config.folders.work)
    log.info("scan %s: %d dpi%s, device %s", folder.name, dpi, " (fine)" if fine else "", device or "default")
    if fine:
        send(events, Event("fine_started", folder.name))
    try:
        result = capture(folder, config.capture, device, dpi)
    except OSError:
        folder.rmdir()
        raise
    job = Job(folder.name, result.pages, dpi, config.capture.duplex, config.profile, result.jammed, fine)
    if result.problem:
        # A request for a fine scan stays: it was not met.
        if result.pages:
            log.warning("scan %s: %s, no PDF is made (%s)", job.id, result.problem, result.message)
            try_to_archive(folder, job, config)
        else:
            log.error("nothing scanned: %s (%s)", result.problem.replace("_", " "), result.message)
        send(events, Event(result.problem, folder.name))
        jobs.remove(folder)
        return None
    clear_fine_request(events)
    jobs.write(folder, job)
    send(events, Event("scanned", folder.name))
    return folder


def too_long(folder: Path, job: Job, config: Config) -> bool:
    """Whether the paper was longer than the scanner can read.

    Neither a jam nor print near the end of the page says so by itself: a short receipt can jam
    too, and a receipt that just fits is complete. Both together do.
    """
    if not job.jammed:
        return False
    tail = round(config.capture.length_mm / 25.4 * job.dpi * config.capture.too_long_percent / 100)
    return any(has_print(pipeline.read_image(folder / page)[tail:], job.dpi) for page in job.pages)


def cut_off(folder: Path, job: Job, sheets: Iterable[Sheet], config: Config) -> bool:
    """Whether the scanner stopped before the paper ended, as it can with paper that went in askew.

    At the full length of a scan that is no fault: a receipt that just fits has no room below it.
    """
    if not any(sheet.cut_off for sheet in sheets):
        return False
    full = config.capture.length_mm / 25.4 * job.dpi * config.capture.too_long_percent / 100
    return any(len(pipeline.read_image(folder / page)) < full for page in job.pages)


def has_print(image: Pixels, dpi: int) -> bool:
    """Whether there is print on a piece of an untouched scan, whatever the tone of its paper."""
    if not image.size:
        return False
    small = shrink(image, 4).min(2)
    dark = np.count_nonzero(small < PRINT_TONE * np.median(small))
    return bool(dark * (4 * 25.4 / dpi) ** 2 >= PRINT_MM2)


def archive(folder: Path, job: Job, config: Config) -> None:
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


def try_to_archive(folder: Path, job: Job, config: Config) -> None:
    """Like ``archive``; a failure is only logged."""
    try:
        archive(folder, job, config)
    except OSError as error:
        log.warning("scan %s is not in the archive: %s", job.id, error)


def description(job: Job, pages: Iterable[str]) -> bytes:
    """scan.json for the archive, where the pages have other names."""
    return (json.dumps({**dataclasses.asdict(job), "pages": list(pages)}, indent=2) + "\n").encode()


def make_sheets(folder: Path, job: Job, config: Config) -> list[Sheet]:
    """The sheets of a job, processed."""
    sheets = pipeline.load_sheets([folder / page for page in job.pages], job.dpi, job.duplex, config)
    for sheet in sheets:
        pipeline.process(sheet, config)
    return sheets


def make_pages(folder: Path, job: Job, config: Config) -> list[Page]:
    """The finished pages of a job, in the order of the PDF."""
    return pages_of(make_sheets(folder, job, config))


def pages_of(sheets: Iterable[Sheet]) -> list[Page]:
    """The sides that are kept."""
    return [Page(side.image, side.natural, sheet.dpi) for sheet in sheets for side in sheet.kept()]


def make_pdf(pages: Sequence[Page], job: Job, config: Config) -> bytes:
    """The PDF of these pages, still without text."""
    images = [(page.image, page.dpi) for page in pages]
    return pdf.make_pdf(images, config.pdf.jpeg_quality, job.id, jobs.time_of(job.id))


def add_text(data: bytes, pages: Sequence[Page], job: Job, config: Config) -> tuple[bytes, Reading | None]:
    """The PDF with searchable text, and what was read. Unchanged if nobody could read it: a PDF
    without text is better than none, whatever goes wrong here. Pages that the cleaning did harm to
    are mended, which needs the text, too."""
    try:
        scanned = jobs.time_of(job.id) or datetime.datetime.now()
        reading = recognise.recognise(pages, config, scanned.date())
        if reading is None:
            return data, None
        if config.mend.enabled:
            data = without_harm(data, pages, reading, job, config)
        return layer.add_text(data, reading.pages), reading
    except Exception as error:
        log.error("scan %s stays without text: %s: %s", job.id, type(error).__name__, error)
        log.debug("details", exc_info=True)
        return data, None


def without_harm(data: bytes, pages: Sequence[Page], reading: Reading, job: Job, config: Config) -> bytes:
    """The PDF, made again if the cleaning did harm to a page. A failure costs only this check."""
    try:
        mended = mend.mend_pages(pages, reading.pages, config)
        changed = any(new is not old for new, old in zip(mended, pages))
        return make_pdf(mended, job, config) if changed else data
    except Exception as error:
        log.error("scan %s was not checked for harm: %s: %s", job.id, type(error).__name__, error)
        log.debug("details", exc_info=True)
        return data


def save_reading(reading: Reading, job: Job, folder: Path) -> None:
    """Text and details as a JSON file. A failure is only logged."""
    data = json.dumps(reading.as_data(), ensure_ascii=False, indent=1) + "\n"
    try:
        write_complete(data.encode(), folder / f"receipt_{job.id}.text.json", replace=True)
    except OSError as error:
        log.warning("the text of scan %s is not in the archive: %s", job.id, error)


def show(data: bytes, job: Job, config: Config) -> None:
    """Lets the desktop part show the PDF. A failure is only logged."""
    try:
        write_complete(data, config.folders.events / PREVIEW, replace=True)
    except OSError as error:
        log.warning("no preview: %s", error)
    name = naming.file_name(config.pdf, job.id)  # Nothing has been read yet.
    send(config.folders.events, Event("fine_finished" if job.fine else "finished", job.id, f"{name}.pdf"))


def process(folder: Path, config: Config) -> Path:
    """Processes one job and delivers its PDF. Returns where it is. The job folder stays."""
    job = jobs.read_description(folder / jobs.DESCRIPTION)
    try_to_archive(folder, job, config)
    sheets = make_sheets(folder, job, config)
    pages = pages_of(sheets)
    data = make_pdf(pages, job, config)
    # Reading the text can take some seconds more, and nobody should wait for that to see the page.
    if jobs.first_time(folder, "shown"):
        show(data, job, config)
    data, reading = add_text(data, pages, job, config)
    name = naming.file_name(config.pdf, job.id, reading)
    target = write_complete(data, config.folders.output / f"{name}.pdf")
    log.info("scan %s: delivered %s (%d kB)", job.id, target, len(data) // 1000)
    if reading and config.text.save_data and config.folders.archive != Path():
        save_reading(reading, job, config.folders.archive)
    if too_long(folder, job, config):
        log.warning("scan %s: the paper was too long, the end is missing", job.id)
        send(config.folders.events, Event("too_long", job.id, target.name))
    elif cut_off(folder, job, sheets, config):
        log.warning("scan %s: the scanner stopped too early, the end is missing", job.id)
        send(config.folders.events, Event("cut_off", job.id, target.name))
    elif reading and config.text.message:
        doubtful = tuple(doubt.detail for doubt in reading.doubts if doubt.detail in ASK_ABOUT)
        if doubtful:
            send(config.folders.events, Event("look_at", job.id, target.name, doubtful))
    return target


def process_claimed(folder: Path, config: Config) -> bool:
    """Processes a job unless another process has it. A job that fails too often is put aside."""
    try:
        return _process_claimed(folder, config)
    except OSError as error:
        # The job folder itself cannot be used, for example because it belongs to another user.
        log.error("scan %s cannot be processed: %s", folder.name, error)
        return False


def _process_claimed(folder: Path, config: Config) -> bool:
    with jobs.claimed(folder) as mine:
        if not mine:
            return True
        attempt = jobs.count_attempt(folder)
        try:
            process(folder, config)
        except Exception as error:  # whatever it is, the scan must not be lost, nor the next one stopped
            log.error("scan %s, attempt %d: %s: %s", folder.name, attempt, type(error).__name__, error)
            log.debug("details", exc_info=True)
            if attempt >= config.processing.attempts:
                log.error("scan %s is put aside: %s", folder.name, jobs.set_aside(folder))
            send(config.folders.events, Event("failed", folder.name))
            return False
        jobs.remove(folder)
        return True


def process_pending(config: Config, first: Path | None = None) -> bool:
    """Processes all jobs that wait, ``first`` before the others. True = all went well."""
    work = config.folders.work
    for folder in jobs.abandoned(work):
        log.error("scan %s was interrupted: %s", folder.name, jobs.set_aside(folder))
    waiting = jobs.pending(work)
    if first is not None:
        waiting = [first, *(folder for folder in waiting if folder != first)]
    # A list, not a generator: every job gets its turn, also after one that failed.
    return all([process_claimed(folder, config) for folder in waiting])


def in_background() -> bool:
    """Splits the program in two: True in the part that lives on without the caller."""
    sys.stdout.flush()
    sys.stderr.flush()
    if os.fork():
        return False
    os.setsid()
    if os.fork():
        os._exit(0)
    null = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(null, stream)
    os.nice(10)
    return True
