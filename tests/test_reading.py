"""Receipts are read on their way to the PDF, and from files."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
import pikepdf
import pytest
from PIL import Image

import synthetic
from conftest import FakeScanner
from fake_service import KEY, FakeService
from receiptscan import cli, doctor, events, files, pdf, workflow
from receiptscan.settings import Config
from receiptscan.text.model import ReadError
from synthetic import Receipt
from test_text import written

Configure = Callable[..., Config]

LINES = {
    "lines": [
        {"bbox_2d": [100, 60, 700, 90], "text": "NORDLYS BOGHANDEL"},
        {"bbox_2d": [100, 600, 300, 630], "text": "TOTAL"},
        {"bbox_2d": [700, 600, 900, 630], "text": "273,45"},
        {"bbox_2d": [100, 800, 700, 830], "text": "Dato 24-12-2026  12:34"},
    ]
}
DETAILS = {
    "merchant": "NORDLYS BOGHANDEL",
    "date_printed": "24-12-2026",
    "time": "12:34",
    "currency": "DKK",
    "items": [{"text": "Alt", "amount": 273.45}],
    "total": 273.45,
    "vat": 54.69,
}


@pytest.fixture
def fake() -> Iterator[FakeService]:
    with FakeService().running() as service:
        service.lines, service.details = LINES, DETAILS
        yield service


@pytest.fixture
def ai_settings(base: Path, fake: FakeService) -> dict[str, object]:
    """What makes the program use the fake service."""
    key = base / "the key"
    key.write_text(KEY, encoding="ascii")
    return {
        "text__readers": '["ai"]',
        "ai__url": fake.url,
        "ai__key_file": json.dumps(str(key)),
        "ai__lines_model": "lines-model",
        "ai__details_model": "details-model",
        "ai__attempts": 1,
    }


@pytest.fixture
def with_ai(configure: Configure, ai_settings: dict[str, object]) -> Callable[..., Config]:
    """A configuration that uses the fake service."""
    return lambda **changes: configure(**{**ai_settings, **changes})


@pytest.fixture
def read(configure: Configure, ai_settings: dict[str, object]) -> Callable[..., int]:
    """The command ``receiptscan read`` with the fake service."""
    configure()
    options = [part for name, value in ai_settings.items() for part in ("--set", f"{name.replace('__', '.')}={value}")]
    return lambda *arguments: cli.main([*options, "read", *arguments])


def notes_of(config: Config) -> list[events.Event]:
    """The notes about what became of a scan; that it was scanned is tested elsewhere."""
    return [event for event in events.take(config.folders.events) if event.kind != "scanned"]


def scanned(config: Config, scanner: FakeScanner, base: Path) -> tuple[Path, list[events.Event]]:
    """Scans and processes one receipt. Returns its PDF and the notes for the desktop."""
    scanner.feed(Receipt())
    assert workflow.scan(config) is not None
    assert workflow.process_pending(config)
    (finished,) = (base / "output").iterdir()
    return finished, notes_of(config)


def test_a_searchable_pdf(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    config = with_ai()
    finished, notes = scanned(config, scanner, base)
    assert written(finished.read_bytes()) == [["NORDLYS BOGHANDEL", "TOTAL ", "273,45", "Dato 24-12-2026  12:34"]]
    assert [note.kind for note in notes] == ["finished"]
    (saved,) = (base / "archive").glob("*.text.json")
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["details"]["total"] == "273.45"
    assert data["doubts"] == []
    assert data["usage"]["tokens"] == {"lines-model": {"in": 100, "out": 20}, "details-model": {"in": 100, "out": 20}}
    assert {request["model"] for request in fake.requests} == {"lines-model", "details-model"}


def test_the_name_says_what_it_is(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    fake.details = {**DETAILS, "total": None}
    config = with_ai(pdf__name="{date}-{merchant}")
    finished, notes = scanned(config, scanner, base)
    assert finished.name == "2026-12-24-Nordlys Boghandel.pdf"
    assert notes[0].file.startswith("receipt_"), "it is shown before it is read"
    assert notes[1].file == finished.name
    scanner.feed(Receipt())
    workflow.scan(config)
    assert workflow.process_pending(config)
    assert sorted(path.name for path in (base / "output").iterdir())[1:] == ["2026-12-24-Nordlys Boghandel_2.pdf"]


def test_the_image_does_not_change(base: Path, scanner: FakeScanner, with_ai: Configure) -> None:
    config = with_ai()
    finished, _ = scanned(config, scanner, base)
    preview = config.folders.events / events.PREVIEW
    images = []
    for path in (finished, preview):
        with pikepdf.open(path) as file:
            (image,) = file.pages[0].images.values()
            images.append(image.read_raw_bytes())
    assert images[0] == images[1]


def test_a_doubtful_total_is_asked_about(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    fake.details = {**DETAILS, "total": 278.45, "date_printed": "2?-12-2026"}
    _, notes = scanned(with_ai(), scanner, base)
    assert [note.kind for note in notes] == ["finished", "look_at"]
    assert notes[1].about == ("total", "date")


def test_the_message_can_be_turned_off(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    fake.details = {**DETAILS, "total": None}
    _, notes = scanned(with_ai(text__message="false"), scanner, base)
    assert [note.kind for note in notes] == ["finished"]


def test_the_next_reader_takes_over(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    fake.codes = [500] * 9
    finished, _ = scanned(with_ai(text__readers='["ai", "tesseract"]'), scanner, base)
    (words,) = written(finished.read_bytes())
    assert "273,45" in [word.strip() for word in words]
    (saved,) = (base / "archive").glob("*.text.json")
    assert json.loads(saved.read_text(encoding="utf-8"))["reader"] == "tesseract"


@pytest.mark.parametrize("answer", ["no list", '{"lines": []}'])
def test_without_text_the_pdf_is_delivered_all_the_same(
    base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService, answer: str
) -> None:
    fake.lines = answer
    finished, notes = scanned(with_ai(), scanner, base)
    assert written(finished.read_bytes()) == [[]]
    assert notes[0].kind == "finished"


def test_text_without_details(base: Path, scanner: FakeScanner, with_ai: Configure, fake: FakeService) -> None:
    fake.details = "nonsense"
    finished, notes = scanned(with_ai(), scanner, base)
    assert "273,45" in written(finished.read_bytes())[0]
    assert [note.kind for note in notes] == ["finished"]


def test_a_mistake_in_the_program_costs_only_the_text(
    base: Path, scanner: FakeScanner, with_ai: Configure, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = with_ai()
    monkeypatch.setattr("receiptscan.text.recognise.recognise", lambda *_: 1 / 0)
    finished, _ = scanned(config, scanner, base)
    assert written(finished.read_bytes()) == [[]]


def test_a_job_tried_again_is_shown_once(base: Path, scanner: FakeScanner, with_ai: Configure) -> None:
    config = with_ai()
    scanner.feed(Receipt())
    assert workflow.scan(config)
    (base / "output").rename(base / "away")  # as if a disk were missing
    assert not workflow.process_pending(config)
    assert not workflow.process_pending(config)
    assert [note.kind for note in notes_of(config)] == ["finished", "failed", "failed"]


# --- receipts that are files -------------------------------------------------


def drawn() -> Image.Image:
    return synthetic.draw(synthetic.FRONT, Receipt())


def test_a_photo(tmp_path: Path, read: Callable[..., int], with_ai: Configure, capsys: pytest.CaptureFixture[str]) -> None:
    """A phone stores a picture lying down and says how to turn it."""
    photo = tmp_path / "-my 'photo'.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    drawn().rotate(90, expand=True).save(photo, exif=exif)
    assert read("--", str(photo)) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown[str(photo)]["details"]["merchant"] == "NORDLYS BOGHANDEL"
    (page,) = files.load(photo, with_ai()).pages
    assert page.image.shape[0] > page.image.shape[1]


def test_a_pdf_gets_text(tmp_path: Path, read: Callable[..., int]) -> None:
    image = np.asarray(drawn())
    source = tmp_path / "old æøå.pdf"
    source.write_bytes(pdf.make_pdf([(image, 300), (image, 300)], 90, "old", None))
    before = source.read_bytes()
    for _ in range(2):
        assert read("--output", str(tmp_path / "new"), str(source)) == 0
    names = sorted(path.name for path in (tmp_path / "new").iterdir())
    assert names == ["old æøå.pdf", "old æøå.text.json", "old æøå_2.pdf", "old æøå_2.text.json"]
    assert len(written((tmp_path / "new" / names[0]).read_bytes())) == 2
    assert source.read_bytes() == before


def test_files_that_are_no_receipts(
    tmp_path: Path, read: Callable[..., int], with_ai: Configure, capsys: pytest.CaptureFixture[str]
) -> None:
    config = with_ai()
    text, empty = tmp_path / "a.txt", tmp_path / "b.pdf"
    text.write_text("Hello", encoding="utf-8")
    with pikepdf.new() as file:
        file.add_blank_page()
        file.save(empty)
    for path in (text, empty):
        with pytest.raises(ReadError, match=path.name):
            files.load(path, config)
    assert read(str(text), str(tmp_path / "missing.jpg")) == 1
    assert capsys.readouterr().out == ""


def test_doctor_asks_the_service(with_ai: Configure) -> None:
    def said(config: Config) -> list[tuple[bool, str]]:
        return [result for result in doctor.check(config) if result[1].startswith("text by")]

    ((good, text),) = said(with_ai())
    assert good
    assert "lines-model, details-model" in text
    ((good, text),) = said(with_ai(ai__details_model="other"))
    assert not good
    assert "no model other" in text
    ((good, text),) = said(with_ai(ai__key_file='""'))
    assert not good
    assert "HTTP 401" in text


def test_somebody_must_read(configure: Configure) -> None:
    configure()
    assert cli.main(["read", "x.jpg"]) == 2
