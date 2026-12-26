"""Files arrive whole, and never on top of others."""

from __future__ import annotations

import os
import resource
import signal
from pathlib import Path

import pytest

from receiptscan.delivery import write_complete


def names(base: Path) -> list[str]:
    """Everything in the folder for finished files, hidden files too."""
    return sorted(path.name for path in (base / "output").iterdir())


def test_names_that_are_taken(base: Path) -> None:
    target = base / "output" / "Køb 'x'.pdf"
    paths = [write_complete(text, target) for text in (b"one", b"two", b"three")]
    assert [path.name for path in paths] == ["Køb 'x'.pdf", "Køb 'x'_2.pdf", "Køb 'x'_3.pdf"]
    assert [path.read_bytes() for path in paths] == [b"one", b"two", b"three"]
    assert len(names(base)) == 3, "no temporary files left"
    assert paths[0].stat().st_mode & 0o777 == 0o644


def test_replacing(base: Path) -> None:
    target = base / "output" / "a.pdf"
    write_complete(b"old", target)
    assert write_complete(b"new", target, replace=True) == target
    assert target.read_bytes() == b"new"


def test_without_links(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_links(*_: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "link", no_links)
    target = base / "output" / "a.pdf"
    assert write_complete(b"one", target) == target
    assert names(base) == ["a.pdf"]


def test_nothing_is_left_when_the_disk_is_full(base: Path) -> None:
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    handler = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (1000, before[1]))
        with pytest.raises(OSError):
            write_complete(b"x" * 100_000, base / "output" / "a.pdf")
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)
        signal.signal(signal.SIGXFSZ, handler)
    assert names(base) == []
