"""Puts files where other programs look for them, complete or not at all."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_complete(data: bytes, target: Path, replace: bool = False) -> Path:
    """Writes a file so that nobody ever sees half of it, and returns its path.

    A hidden file is written first and then given its name. If that name is taken, the file is
    called name_2, name_3 and so on, unless ``replace`` is set. Raises OSError, for example when
    the disk is full; nothing is left behind then.
    """
    handle, name = tempfile.mkstemp(prefix=f".{target.name[:100]}.", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            os.fchmod(file.fileno(), 0o644)
        if replace:
            temporary.replace(target)
            return target
        return _give_name(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def rename(source: Path, target: Path) -> Path:
    """Gives a file another name, or name_2 and so on if it is taken, and returns its new path."""
    new = _give_name(source, target)
    source.unlink(missing_ok=True)
    return new


def _give_name(temporary: Path, target: Path) -> Path:
    number, candidate = 1, target
    while True:
        try:
            # A link fails if the name exists; a rename would silently replace the other file.
            os.link(temporary, candidate)
            return candidate
        except FileExistsError:
            number += 1
            candidate = target.with_name(f"{target.stem}_{number}{target.suffix}")
        except OSError:
            # A file system without links, for example a network drive
            if candidate.exists():
                raise
            temporary.rename(candidate)
            return candidate
