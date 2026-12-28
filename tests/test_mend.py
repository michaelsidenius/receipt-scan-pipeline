"""Harm that the cleaning did is found and mended, and good pages are left alone."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import numpy as np
import pytest

import synthetic
from conftest import FakeScanner
from fake_service import KEY, FakeService
from receiptscan import doctor, mend, pipeline, workflow
from receiptscan.settings import Config
from receiptscan.text.model import Page, PageText, ReadError, Span
from synthetic import Receipt
from test_workflow import pictures

Configure = Callable[..., Config]

LINE = slice(90, 140)
"""Rows of the first line of a drawn receipt."""


@pytest.fixture
def fake() -> Iterator[FakeService]:
    with FakeService().running() as service:
        yield service


@pytest.fixture
def config(base: Path, configure: Configure, fake: FakeService) -> Config:
    """Everything is looked for, with the fake service."""
    key = base / "the key"
    key.write_text(KEY, encoding="ascii")
    return configure(
        text__readers='["ai"]',
        ai__url=fake.url,
        ai__key_file=json.dumps(str(key)),
        ai__lines_model="lines-model",
        ai__attempts=1,
        mend__enabled="true",
        mend__model="grain-model",
    )


def text_of(lines: list[str], shape: tuple[int, ...]) -> PageText:
    """Where the lines of a drawn receipt stand."""
    spans = []
    for number, line in enumerate(lines):
        if line:
            top = 90 + number * 58
            right = 60 + 23 * len(line)
            spans.append(Span(line, (60 / shape[1], top / shape[0], right / shape[1], (top + 45) / shape[0])))
    return PageText(tuple(spans))


@pytest.fixture
def page() -> Page:
    """A drawn receipt that was cleaned well."""
    natural = np.asarray(synthetic.draw(synthetic.FRONT, Receipt()))
    return Page(np.where(natural < 128, 0, 255).astype(np.uint8), natural, synthetic.DPI)


@pytest.fixture
def text(page: Page) -> PageText:
    return text_of(synthetic.FRONT, page.image.shape)


def with_grain(page: Page) -> Page:
    """As cleaning once left coloured paper."""
    dots = np.random.default_rng(3).random(page.image.shape[:2]) < 0.2
    dots[:600] = False
    image = page.image.copy()
    image[dots] = 90
    return dataclasses.replace(page, image=image)


def without(page: Page, columns: slice) -> Page:
    """The first line of print is gone in these columns."""
    image = page.image.copy()
    image[LINE, columns] = 255
    return dataclasses.replace(page, image=image)


def test_a_good_page_stays_as_it_is(page: Page, text: PageText, config: Config, fake: FakeService) -> None:
    (mended,) = mend.mend_pages([page], [text], config)
    assert mended is page
    assert fake.requests == [], "nothing is sent without a reason"


@pytest.mark.parametrize("columns", [slice(60, 460), slice(250, 330)])
def test_lost_print_is_put_back(page: Page, text: PageText, config: Config, columns: slice) -> None:
    damaged = without(page, columns)
    assert mend.missing_print(damaged, text, 0.4) == [text.spans[0].box]
    (mended,) = mend.mend_pages([damaged], [text], config)
    assert mend.missing_print(mended, text, 0.4) == []
    dark = page.image[LINE, columns] < 128
    assert (mended.image[LINE, columns][dark] < 128).mean() > 0.95
    assert np.array_equal(mended.image[200:], damaged.image[200:]), "the rest is not touched"


@pytest.mark.parametrize("ink", [30, 110])
def test_print_that_became_stronger_is_not_lost(page: Page, text: PageText, ink: int) -> None:
    natural = np.asarray(synthetic.draw(synthetic.FRONT, Receipt(ink=ink)))
    assert mend.missing_print(dataclasses.replace(page, natural=natural), text, 0.4) == []


def test_places_at_the_edge_and_without_size(page: Page) -> None:
    odd = PageText((Span("a", (0, 0, 1, 1)), Span("b", (1, 1, 1, 1)), Span("c", (0.99, 0.99, 1, 1))))
    assert mend.missing_print(page, odd, 0.4) == []
    assert mend.grain(page, odd) == 0
    assert mend.put_back(page, [span.box for span in odd.spans], mend.clarify.Settings()).shape == page.image.shape


def test_the_model_decides_about_grain(page: Page, text: PageText, config: Config, fake: FakeService) -> None:
    grainy = with_grain(page)
    assert mend.grain(page, text) < 1
    assert mend.grain(grainy, text) > 40
    (kept,) = mend.mend_pages([grainy], [text], config)
    assert kept is grainy
    fake.grain = {"noise": True}
    (mended,) = mend.mend_pages([grainy], [text], config)
    assert mend.grain(mended, text) < 1
    assert mend.missing_print(mended, text, 0.4) == []
    assert len(fake.requests) == 2
    assert [part["type"] for part in fake.requests[0]["messages"][0]["content"]] == ["image_url", "image_url", "text"]


@pytest.mark.parametrize("answer", ["[]", "nonsense", '{"other": 1}', '{"noise": "yes"}'])
def test_an_odd_answer_changes_nothing(page: Page, text: PageText, config: Config, fake: FakeService, answer: str) -> None:
    grainy = with_grain(page)
    fake.grain = answer
    assert mend.mend_pages([grainy], [text], config) == [grainy]


def test_lost_print_is_found_without_the_service(page: Page, text: PageText, config: Config, fake: FakeService) -> None:
    fake.codes = [500] * 9
    damaged = without(with_grain(page), slice(60, 460))
    (mended,) = mend.mend_pages([damaged], [text], config)
    assert mend.missing_print(mended, text, 0.4) == []


def test_coloured_paper_keeps_its_colour(config: Config) -> None:
    natural = np.full((400, 400, 3), (180, 180, 180), dtype=np.uint8)
    natural[100:200] = (180, 170, 90)
    image = mend.gentle(natural, config.stages["clarify"])
    assert (image[0] == 255).all()
    red, green, blue = image[150, 200].astype(int)
    assert min(red, green) - blue > 80


def broken(*_: object) -> None:
    raise ZeroDivisionError


@pytest.mark.parametrize(
    ("harm", "enabled", "complete"), [(True, "true", True), (True, "false", False), (False, "true", True)]
)
def test_on_the_way_to_the_pdf(  # noqa: PLR0917
    base: Path,
    scanner: FakeScanner,
    configure: Configure,
    monkeypatch: pytest.MonkeyPatch,
    harm: bool,
    enabled: str,
    complete: bool,
) -> None:
    """A cleaning that takes all print of the lower half away. Tesseract would read the damaged
    image, so the text comes from a reader that sees the untouched one."""
    config = configure(text__readers='["tesseract"]', mend__enabled=enabled, processing__languages="eng")
    process = pipeline.process

    def careless(sheet: pipeline.Sheet, settings: Config) -> None:
        process(sheet, settings)
        for side in sheet.kept() if harm else []:
            side.image = side.image.copy()
            side.image[len(side.image) // 2 :] = 255

    monkeypatch.setattr(pipeline, "process", careless)
    tesseract = workflow.recognise.readers.load("tesseract")
    read = tesseract.read
    monkeypatch.setattr(
        tesseract,
        "read",
        lambda pages, *rest: read([dataclasses.replace(page, image=page.natural) for page in pages], *rest),
    )
    scanner.feed(Receipt())
    assert workflow.scan(config)
    assert workflow.process_pending(config)
    (finished,) = (base / "output").iterdir()
    (picture,) = pictures(finished)
    lower = np.asarray(picture)[picture.height // 2 :].min(2)
    assert ((lower < 100).mean() > 0.01) == complete


@pytest.mark.parametrize("where", ["looking for harm", "making the PDF again"])
def test_a_mistake_in_this_check_costs_only_the_check(
    base: Path, scanner: FakeScanner, configure: Configure, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    config = configure(text__readers='["tesseract"]', mend__enabled="true", processing__languages="eng")

    def mended(pages: Sequence[Page], *rest: object) -> list[Page]:
        monkeypatch.setattr(workflow, "make_pdf", broken)
        return [dataclasses.replace(page) for page in pages]

    monkeypatch.setattr(mend, "mend_pages", broken if where == "looking for harm" else mended)
    scanner.feed(Receipt())
    assert workflow.scan(config)
    assert workflow.process_pending(config)
    (saved,) = (base / "archive").glob("*.text.json")
    assert "273,45" in saved.read_text(encoding="utf-8")


def test_doctor(config: Config, configure: Configure) -> None:
    def said(config: Config) -> list[tuple[bool, str]]:
        return [result for result in doctor.check(config) if result[1].startswith("harm")]

    ((good, words),) = said(config)
    assert good
    assert "grain-model" in words
    ((good, words),) = said(dataclasses.replace(config, mend=dataclasses.replace(config.mend, model="other")))
    assert not good
    assert "no model other" in words
    ((good, words),) = said(configure(mend__enabled="true"))
    assert not good
    assert "text.readers" in words
    ((good, words),) = said(configure(mend__enabled="true", text__readers='["tesseract"]'))
    assert good
    assert said(configure()) == []


def test_a_question_of_your_own(page: Page, text: PageText, config: Config, fake: FakeService, tmp_path: Path) -> None:
    question = tmp_path / "æ 'question'.txt"
    question.write_text("Is it ugly?", encoding="utf-8")
    own = dataclasses.replace(config, mend=dataclasses.replace(config.mend, question=question))
    mend.mend_pages([with_grain(page)], [text], own)
    assert fake.requests[0]["messages"][0]["content"][-1]["text"] == "Is it ugly?"
    question.unlink()
    with pytest.raises(ReadError, match="cannot read the question"):
        mend.check(own)
