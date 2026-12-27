"""A scan on its way through the program: one folder with the images and scan.json.

The folder is made when the paper is read, and removed when the PDF has been delivered. If
the computer is switched off or the disk is full in between, it stays, and is processed with
the next scan. scan.json is written last, so a folder without it is a scan still going on.
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime
import fcntl
import json
import os
import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

DESCRIPTION = "scan.json"
FAILED = "failed"
ID_FORMAT = "%Y%m%d_%H%M%S"
ABANDONED_SECONDS = 3600
"""A folder without scan.json this old belongs to a scan that was interrupted."""


class JobError(RuntimeError):
    """A job folder cannot be used."""


@dataclass(frozen=True)
class Job:
    """What is known about a scan besides its images."""

    id: str
    """Date and time of the scan, for example 20261224_183000."""
    pages: tuple[str, ...]
    """File names in the folder, in the order of the scan."""
    dpi: int
    duplex: bool = True
    profile: str = ""
    """Scanner profile the scan was made with."""
    jammed: bool = False
    fine: bool = False


def create_folder(work: Path, now: datetime.datetime | None = None) -> Path:
    """A new, empty job folder. Its name is the id; two scans in one second get different ones."""
    stamp = (now or datetime.datetime.now()).strftime(ID_FORMAT)
    for number in range(1, 1000):
        folder = work / (stamp if number == 1 else f"{stamp}_{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise JobError(f"{work}: too many scans in one second")


def time_of(identifier: str) -> datetime.datetime | None:
    """When a scan was made, from its id; None if the id does not say."""
    try:
        return datetime.datetime.strptime(identifier[:15], ID_FORMAT)
    except ValueError:
        return None


def first_time(folder: Path, what: str) -> bool:
    """True once per job and ``what``: a job that is tried again must not do everything again."""
    try:
        (folder / f".{what}").touch(exist_ok=False)
        return True
    except FileExistsError:
        return False


def write(folder: Path, job: Job) -> None:
    """Completes the folder: from now on it can be processed."""
    temporary = folder / f".{DESCRIPTION}"
    temporary.write_text(json.dumps(dataclasses.asdict(job), indent=2) + "\n", encoding="utf-8")
    temporary.replace(folder / DESCRIPTION)


def read_description(path: Path) -> Job:
    """The job from its scan.json or from the copy in the archive. Raises JobError."""
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
        kinds = {"id": str, "pages": list, "dpi": int, "duplex": bool, "profile": str, "jammed": bool, "fine": bool}
        if set(values) != set(kinds) or any(type(values[name]) is not kind for name, kind in kinds.items()):
            raise ValueError("unexpected content")
        pages = tuple(values.pop("pages"))
        # Names only: a description must not lead to files elsewhere.
        if not pages or any(not isinstance(page, str) or page != Path(page).name or page == ".." for page in pages):
            raise ValueError("unexpected page names")
        return Job(pages=pages, **values)
    except (OSError, ValueError, TypeError) as error:
        raise JobError(f"{path}: {error}") from error


def pending(work: Path) -> list[Path]:
    """Complete job folders, oldest first."""
    return sorted(path.parent for path in work.glob(f"[0-9]*/{DESCRIPTION}"))


def abandoned(work: Path) -> list[Path]:
    """Folders of scans that were interrupted."""
    limit = time.time() - ABANDONED_SECONDS
    found = []
    for folder in sorted(work.glob("[0-9]*")):
        # Another process may be deleting the folder right now.
        with contextlib.suppress(FileNotFoundError):
            if folder.stat().st_mtime < limit and folder.is_dir() and not (folder / DESCRIPTION).exists():
                found.append(folder)
    return found


def _is_still(path: Path, handle: int) -> bool:
    """Whether the open file is the one that has this name now."""
    try:
        return os.path.samestat(os.fstat(handle), path.stat())
    except FileNotFoundError:
        return False


@contextlib.contextmanager
def claimed(folder: Path) -> Iterator[bool]:
    """Holds the job for this process while the block runs; gives False if another one has it or it is done.

    The lock is on scan.json, which is there exactly as long as there is something to do. A file of
    its own for the lock could be made anew by one process while another is deleting the folder.
    Raises OSError if this user may not work on it.
    """
    try:
        handle = os.open(folder / DESCRIPTION, os.O_RDWR | os.O_CLOEXEC)
    except FileNotFoundError:
        yield False
        return
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        # Finished and removed by another process just before? The name may even be in use again, by a new scan in
        # the same second: then the lock is on the old file and says nothing about the new one.
        yield _is_still(folder / DESCRIPTION, handle)
    finally:
        os.close(handle)


def count_attempt(folder: Path) -> int:
    """Notes that processing starts, and returns how many times it has by now."""
    path = folder / "attempts"
    try:
        number = int(path.read_text(encoding="ascii"))
    except (OSError, ValueError):
        number = 0
    path.write_text(f"{number + 1}\n", encoding="ascii")
    return number + 1


def set_aside(folder: Path) -> Path:
    """Moves a job that cannot be processed to the folder ``failed``, where it is left alone."""
    place = folder.parent / FAILED
    place.mkdir(exist_ok=True)
    target = place / folder.name
    if target.exists():
        target = place / f"{folder.name}_{time.time_ns()}"
    folder.rename(target)
    return target


def remove(folder: Path) -> None:
    """Deletes a job that is done."""
    # scan.json first, so that a half deleted folder is not processed again
    (folder / DESCRIPTION).unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)
