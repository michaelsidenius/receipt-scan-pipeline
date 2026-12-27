"""Very pale print is drawn again, and only that."""

from __future__ import annotations

import numpy as np
import pytest

import synthetic
from receiptscan.images import average_where, gray
from receiptscan.model import Side
from receiptscan.stages import pale_print
from synthetic import Receipt
from test_stages import CLEANING, run, sheet_of, text_of

FADED = Receipt(ink=95, fade=0.8)
"""Dark brown on the left, hardly darker than the paper on the right, where the amounts are."""


def cleaned(receipt: Receipt, *more: str, **changes: object) -> Side:
    """The front after the cleaning and these other stages."""
    return run(sheet_of(receipt), [*CLEANING, *more], **changes).sides[0]


def darkness_on_the_right(side: Side) -> float:
    """How dark the darkest one percent of the area with the amounts is, 0-1."""
    tones = gray(side.image)
    height, width = tones.shape
    return 1 - float(np.percentile(tones[: height // 2, width // 2 : round(width * 0.75)], 1))


def test_faded_amounts_become_dark() -> None:
    before, after = cleaned(FADED), cleaned(FADED, "pale_print")
    assert after.notes["pale_percent"] > 40
    assert darkness_on_the_right(before) < 0.5, "otherwise this receipt does not show the problem"
    assert darkness_on_the_right(after) > 0.8
    assert (after.image <= before.image).all(), "nothing becomes lighter"
    assert np.median(after.image) == 255


def test_faded_amounts_can_be_read() -> None:
    side = run(sheet_of(FADED), [*CLEANING, "pale_print", "trim", "orientation"], processing__languages="eng").sides[0]
    assert "273,45" in text_of(side)


@pytest.mark.parametrize(
    "receipt",
    [
        Receipt(),
        Receipt(back=synthetic.BACK, shine=0.2),
        Receipt(tint=(215, 205, 125)),
        Receipt(header=True),
        Receipt(front=[]),
    ],
    ids=["plain", "shining through", "tinted", "grey bar", "empty"],
)
def test_other_pages_are_not_touched(receipt: Receipt) -> None:
    assert np.array_equal(cleaned(receipt, "pale_print").image, cleaned(receipt).image)


def test_it_can_be_turned_off() -> None:
    assert np.array_equal(cleaned(FADED, "pale_print", pale_print__faded_page=1).image, cleaned(FADED).image)


def test_nothing_happens_without_the_stage_tone() -> None:
    sheet = sheet_of(FADED)
    before = sheet.sides[0].image
    assert run(sheet, ["pale_print"]).sides[0].image is before


def test_the_evened_page_ends_when_the_page_is_moved() -> None:
    side = cleaned(FADED)
    assert side.evened is not None
    side.reshape(lambda image: image[10:])
    assert side.evened is None


@pytest.mark.parametrize(
    ("height_mm", "width_mm", "tone", "expected"),
    [
        (2.5, 1.5, 0.7, "letter"),
        (0.3, 0.3, 0.7, "speck"),
        (20, 0.5, 0.7, "neither"),  # a crease
        (0.5, 30, 0.7, "letter"),  # a printed line
        (2.5, 1.5, 0.9, "neither"),  # a shadow
    ],
)
def test_what_a_mark_is(height_mm: float, width_mm: float, tone: float, expected: str) -> None:
    dpi = 150
    page = np.ones((200, 300), dtype=np.float32)
    height, width = round(height_mm / 25.4 * dpi), round(width_mm / 25.4 * dpi)
    page[20 : 20 + height, 20 : 20 + width] = tone
    letters, specks = pale_print.letters_and_specks(page, dpi, pale_print.Settings())
    found = "letter" if letters[21, 21] else "speck" if specks[21, 21] else "neither"
    assert found == expected
    assert not letters[0, 0] and not specks[0, 0]


def test_average_of_some_places() -> None:
    values = np.zeros((40, 40), dtype=np.float32)
    values[:, 20:] = 1
    where = np.zeros((40, 40), dtype=np.bool_)
    where[:, 30:] = True
    average, amount = average_where(values, where, 3)
    assert average[20, 35] == pytest.approx(1), "the zeros elsewhere do not count"
    assert amount[20, 5] == 0
