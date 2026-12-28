"""Reads the paper by running a scan program such as scanimage."""

from __future__ import annotations

import logging
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .settings import Capture

log = logging.getLogger("receiptscan")

GRACE_SECONDS = 15
"""How long a scan that is stopped may take to leave the scanner in order."""


@dataclass(frozen=True)
class Captured:
    """What came out of a scan."""

    pages: tuple[str, ...]
    """File names; empty if nothing was scanned."""
    jammed: bool
    problem: str
    """The kind of event that tells why there is nothing to deliver: nothing was scanned, or the scan was cancelled
    and the pages are not complete. Empty if all is well."""
    message: str
    """The last line the program wrote."""


def fill_in(command: tuple[str, ...], values: dict[str, str]) -> list[str]:
    """The command with {name} replaced. Every argument stays one argument, whatever is in the values."""
    result = []
    for argument in command:
        filled = argument
        for name, value in values.items():
            filled = filled.replace("{" + name + "}", value)
        result.append(filled)
    return result


def _run(command: list[str], folder: Path, timeout: float) -> tuple[int, str]:
    """Exit code and last line of output. Raises OSError if the program cannot be started."""
    with subprocess.Popen(
        command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as process:
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Ask first: a program that is killed cannot tell the scanner to stop.
            process.terminate()
            try:
                output, _ = process.communicate(timeout=GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                output, _ = process.communicate()
            log.warning("scan stopped after %.0f seconds", timeout)
    lines = [line for line in output.decode(errors="replace").splitlines() if line.strip()]
    return process.returncode, lines[-1].strip() if lines else ""


def find_pages(folder: Path) -> tuple[str, ...]:
    """The finished pages. scanimage calls a page page_001.pnm.part until it is complete."""
    return tuple(
        sorted(path.name for path in folder.iterdir() if re.fullmatch(r"page_\d+\.\w+", path.name) and path.stat().st_size)
    )


def problem_of(code: int, settings: Capture) -> str:
    """What an exit code means when there is no page. Whatever is not known counts as a refusal."""
    meanings = {"jam": settings.jam_codes, "cover_open": settings.cover_codes, "no_paper": settings.empty_codes}
    return next((kind for kind, codes in meanings.items() if code in codes), "rejected")


def outcome(code: int, pages: tuple[str, ...], settings: Capture) -> str:
    """The problem of a scan with this exit code and these pages; empty if the pages can be used."""
    if not pages:
        return problem_of(code, settings)
    return "cancelled" if code in settings.cancel_codes else ""


def capture(folder: Path, settings: Capture, device: str, dpi: int) -> Captured:
    """Scans all paper in the feeder into the folder.

    Pages count, not the exit code: some scanners end a batch with a jam that is none. Only opening the cover is
    different, because nobody does that by accident: it cancels the scan.
    Raises OSError if the scan program cannot be started.
    """
    length = f"{settings.length_mm:g}"
    command = fill_in(settings.command, {"device": device, "dpi": str(dpi), "length_mm": length})
    code, message = 0, ""
    pages: tuple[str, ...] = ()
    for attempt in range(1, settings.attempts + 1):
        code, message = _run(command, folder, settings.timeout)
        pages = find_pages(folder)
        if pages or code not in settings.retry_codes:
            break
        log.info("attempt %d: scanner refused (%s)", attempt, message)
        time.sleep(settings.retry_pause)
    log.info("scan program ended with code %d: %s; %d page(s)", code, message, len(pages))
    return Captured(pages, code in settings.jam_codes, outcome(code, pages, settings), message)
