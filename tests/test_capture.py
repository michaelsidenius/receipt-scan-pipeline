"""Running the scan program."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import FakeScanner
from receiptscan import capture as module
from receiptscan.capture import capture, fill_in, find_pages
from receiptscan.settings import Config
from synthetic import Receipt

Configure = Callable[..., Config]


def test_every_argument_stays_one_argument() -> None:
    command = fill_in(("--device-name={device}", "{length_mm}", "{other}"), {"device": "a b;'{dpi}", "length_mm": "355.5"})
    assert command == ["--device-name=a b;'{dpi}", "355.5", "{other}"]


def test_pages(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    scanner.feed(Receipt())
    result = capture(base / "work", configure().capture, "-odd 'device'", 300)
    assert result.pages == ("page_001.pnm", "page_002.pnm")
    assert not result.jammed and not result.problem
    assert result.message == "fake scanner: code 0"
    assert scanner.calls() == [repr(["-odd 'device'", "300", "355.5"])]


def test_refused_a_few_times(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    scanner.feed(Receipt())
    scanner.answer(4, 4, 0)
    result = capture(base / "work", configure().capture, "", 300)
    assert result.pages and not result.problem
    assert len(scanner.calls()) == 3


def test_refused_always(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    scanner.answer(4)
    result = capture(base / "work", configure(capture__attempts=3).capture, "", 300)
    assert result.problem == "rejected" and not result.pages
    assert len(scanner.calls()) == 3


@pytest.mark.parametrize(
    ("code", "problem"),
    [(0, "no_paper"), (6, "jam"), (7, "no_paper"), (8, "cover_open"), (9, "rejected")],
)
def test_other_answers_are_not_tried_again(
    base: Path, scanner: FakeScanner, configure: Configure, code: int, problem: str
) -> None:
    scanner.answer(code)
    result = capture(base / "work", configure().capture, "", 300)
    assert not result.pages and result.problem == problem
    assert len(scanner.calls()) == 1


def test_jam(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    scanner.feed(Receipt())
    scanner.answer(6)
    result = capture(base / "work", configure().capture, "", 300)
    assert result.jammed and len(result.pages) == 2


@pytest.mark.parametrize(("codes", "problem"), [("[8]", "cancelled"), ("[]", "")])
def test_opening_the_cover_cancels(base: Path, scanner: FakeScanner, configure: Configure, codes: str, problem: str) -> None:
    scanner.feed(Receipt(), stop_mm=40)
    scanner.answer(8)
    result = capture(base / "work", configure(capture__cancel_codes=codes).capture, "", 300)
    assert result.problem == problem and not result.jammed and len(result.pages) == 2


def test_unfinished_pages_do_not_count(base: Path) -> None:
    folder = base / "work"
    for name in ("page_002.pnm", "page_001.pnm", "page_003.pnm.part", "scan.json"):
        (folder / name).write_bytes(b"x")
    (folder / "page_004.pnm").touch()
    assert find_pages(folder) == ("page_001.pnm", "page_002.pnm")


def test_a_scan_that_hangs_is_stopped(
    base: Path, scanner: FakeScanner, configure: Configure, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "GRACE_SECONDS", 2)
    (scanner.state / "slow").touch()
    started = time.monotonic()
    result = capture(base / "work", configure(capture__timeout=1).capture, "", 300)
    assert not result.pages
    assert time.monotonic() - started < 10


def test_a_missing_program(base: Path, configure: Configure) -> None:
    with pytest.raises(OSError):
        capture(base / "work", configure(capture__command='["no-such-program"]').capture, "", 300)
