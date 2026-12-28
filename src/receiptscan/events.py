"""Notes from the scanning part to the desktop part.

Scanning is often started by a system service that cannot open windows, so it only leaves
notes: one small file per event, which the desktop part reads and deletes.
"""

from __future__ import annotations

import contextlib
import json
import logging
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .delivery import write_complete

log = logging.getLogger("receiptscan")

KINDS = (
    "scanned",
    "finished",
    "fine_started",
    "fine_finished",
    "too_long",
    "cut_off",
    "jam",
    "no_paper",
    "cover_open",
    "cancelled",
    "rejected",
    "failed",
    "look_at",
)
SILENT = frozenset(("scanned", "finished"))
"""Good news without a message: the paper is through and the next one can be fed; the PDF can be shown."""
FINE_REQUEST = "fine-request"
PREVIEW = "latest.pdf"
"""A copy of the newest PDF: the original may be collected by another program at once."""
KEEP_SECONDS = 600
"""Older notes are of no interest: nobody was there to read them."""


@dataclass(frozen=True)
class Event:
    """Something the person at the scanner may want to know."""

    kind: str
    """One of KINDS."""
    scan: str = ""
    """Id of the scan it is about."""
    file: str = ""
    """Name of the PDF."""
    about: tuple[str, ...] = ()
    """The details it is about, for example total and date."""


def send(folder: Path, event: Event) -> None:
    """Leaves a note. Never stops the scan: a note that cannot be written is only logged."""
    try:
        for old in folder.glob("event-*.json"):
            # The desktop part may be deleting it right now.
            with contextlib.suppress(FileNotFoundError):
                if old.stat().st_mtime < time.time() - KEEP_SECONDS:
                    old.unlink()
        data = json.dumps(asdict(event)).encode()
        write_complete(data, folder / f"event-{time.time_ns()}.json")
    except OSError as error:
        log.warning("no message to the desktop: %s", error)


def take(folder: Path) -> list[Event]:
    """Reads and deletes all notes, oldest first. Old and unreadable ones are only deleted."""
    found = []
    for path in sorted(folder.glob("event-*.json")):
        try:
            fresh = path.stat().st_mtime >= time.time() - KEEP_SECONDS
            content = path.read_bytes()
            # Before anything can go wrong: what stays here would start this part again and again.
            path.unlink()
            event = Event(**json.loads(content))
            event = replace(event, about=tuple(str(name) for name in event.about))
        except (OSError, ValueError, TypeError) as error:
            log.warning("%s: %s", path, error)
            continue
        if fresh and event.kind in KINDS:
            found.append(event)
    return found


def request_fine(folder: Path) -> None:
    """Asks for a fine scan of the next receipt."""
    (folder / FINE_REQUEST).touch()


def fine_requested(folder: Path, minutes: int) -> bool:
    """Whether the next scan shall be a fine one. An old request does not count."""
    try:
        return (folder / FINE_REQUEST).stat().st_mtime >= time.time() - minutes * 60
    except OSError:
        return False


def clear_fine_request(folder: Path) -> None:
    """The request has been met, or is too old."""
    try:
        (folder / FINE_REQUEST).unlink(missing_ok=True)
    except OSError as error:
        log.warning("cannot remove the request for a fine scan: %s", error)
