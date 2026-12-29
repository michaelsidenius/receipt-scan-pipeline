"""Each step of the image processing on drawn receipts."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pytest
from PIL import Image, ImageDraw

import synthetic
from receiptscan import ocr, pipeline, settings, stages
from receiptscan.images import gray, ink_box, rotate
from receiptscan.model import PAPER_LEVEL, Sheet, Side, Word
from receiptscan.stages import order, orientation, straighten, vanished
from receiptscan.stages.paper import find_paper
from synthetic import Receipt

CONFIG = settings.load(profile="canon-p208ii", assignments=["processing.languages=eng"])


def sheet_of(receipt: Receipt) -> Sheet:
    images = [pipeline.without_filling(page) for page in synthetic.scan(receipt)]
    return Sheet(1, [Side(f"side {number}", image) for number, image in enumerate(images, 1)], synthetic.DPI)


def run(sheet: Sheet, names: Sequence[str], **changes: object) -> Sheet:
    config = settings.load(profile="canon-p208ii", assignments=[f"{k.replace('__', '.')}={v}" for k, v in changes.items()])
    context = stages.Context(lambda image, dpi: ocr.read_words(image, "eng", dpi))
    for name in names:
        stages.load(name).run(sheet, config.stages[name], context)
    return sheet


def text_of(side: Side) -> str:
    return " ".join(word.text for word in side.words)


def size_mm(side: Side) -> tuple[float, float]:
    height, width = side.image.shape[:2]
    return width * 25.4 / synthetic.DPI, height * 25.4 / synthetic.DPI


def test_filling_is_cut_off() -> None:
    page = synthetic.scan(Receipt(length_mm=60), filling=500)[0]
    assert len(page) - len(pipeline.without_filling(page)) == pytest.approx(500, abs=2)
    assert len(pipeline.without_filling(np.full((100, 100, 3), 238, np.uint8))) == 100


@pytest.mark.parametrize("angle", [0, 6, -11])
def test_paper_is_found_and_cut_out(angle: float) -> None:
    receipt = Receipt(angle=angle, width_mm=80, length_mm=100)
    sheet = run(sheet_of(receipt), ["paper"], paper__shadow_side_mm=0, paper__shadow_end_mm=0)
    lean = np.sin(np.radians(abs(angle)))
    expected = 80 * np.cos(np.radians(angle)) + 100 * lean, 100 * np.cos(np.radians(angle)) + 80 * lean
    for side in sheet.sides:
        assert size_mm(side) == pytest.approx(expected, abs=3)
        assert np.median(gray(side.image)) * 255 == pytest.approx(PAPER_LEVEL, abs=3)


def test_print_shining_through_is_removed() -> None:
    receipt = Receipt(shine=0.25, bar=True, back=["Kort tekst"])
    before = run(sheet_of(receipt), ["paper"]).sides[1].image
    after = run(sheet_of(receipt), ["paper", "shine_through"]).sides[1].image
    # Rows with print on the front only
    rows = slice(400, 800)
    assert np.percentile(before[rows].min(2), 1) < PAPER_LEVEL * 0.91
    assert np.percentile(after[rows].min(2), 1) > PAPER_LEVEL * 0.95


def test_an_empty_side_is_left_out() -> None:
    sheet = run(sheet_of(Receipt(shine=0.2)), ["paper", "shine_through", "tone", "blank"])
    assert not sheet.sides[0].dropped
    assert sheet.sides[1].dropped


def test_a_short_note_by_hand_is_kept() -> None:
    sheet = run(sheet_of(Receipt(back=["Gave til Ida"])), ["paper", "shine_through", "tone", "blank"])
    assert not sheet.sides[1].dropped


def marked(marks: Sequence[tuple[float, float, float, float]]) -> Sheet:
    """A sheet with a printed front and a back that is white but for these marks: left, top, width, height in mm."""
    front = np.asarray(synthetic.draw(synthetic.FRONT, Receipt()))
    back = np.full_like(front, 255)
    for mark in marks:
        left, top, width, height = (synthetic.pixels(value) for value in mark)
        back[top : top + height, left : left + width] = 40
    return Sheet(1, [Side("side 1", front), Side("side 2", back)], synthetic.DPI)


@pytest.mark.parametrize(
    ("marks", "empty"),
    [
        ([(5, 0, 30, 0.7)], True),  # the shadow of the edge
        ([(10, 60, 50, 0.4), (30, 20, 1.3, 9)], True),  # a crease and a tear
        ([(10, 60, 6, 2.5)], False),  # high enough to be writing
        ([(5 + 3 * number, 40, 1, 2) for number in range(8)], False),  # letters are short
    ],
)
def test_creases_are_no_print(marks: list[tuple[float, float, float, float]], empty: bool) -> None:
    assert bool(run(marked(marks), ["blank"]).sides[1].dropped) == empty
    assert not run(marked(marks), ["blank"], blank__line_width_mm=0).sides[1].dropped


def test_a_leaning_crease_is_no_print() -> None:
    sheet = marked([])
    page = Image.fromarray(sheet.sides[1].image)
    ImageDraw.Draw(page).line((100, 300, 700, 900), fill=(40, 40, 40), width=6)
    sheet.sides[1].image = np.asarray(page)
    assert run(sheet, ["blank"]).sides[1].dropped


def test_a_sheet_with_two_empty_sides_keeps_one() -> None:
    sheet = run(sheet_of(Receipt(front=[])), ["paper", "shine_through", "tone", "blank"])
    assert len(sheet.kept()) >= 1


VANISHED = 218
"""Print that is hardly darker than the paper: the page looks blank."""
FIRST_STAGES = ["paper", "shine_through", "tone", "vanished", "blank"]


def test_print_that_has_vanished_is_brought_back() -> None:
    without = run(sheet_of(Receipt(ink=VANISHED)), ["paper", "shine_through", "tone", "blank"])
    assert all(side.notes["ink_mm2"] < 5 for side in without.sides)
    sheet = run(sheet_of(Receipt(ink=VANISHED)), [*FIRST_STAGES, "clarify", "orientation"])
    assert [side.name for side in sheet.kept()] == ["side 1"]
    page = sheet.kept()[0]
    assert page.notes["brought_back"]
    assert "BOGHANDEL" in text_of(page) and "273,45" in text_of(page)
    assert np.median(page.image) == 255
    # A model that reads the page must see the print, too.
    assert gray(page.natural).min() < 0.3 and page.natural.shape == page.image.shape
    assert gray(page.original).min() > 0.6 and page.original.shape == page.image.shape, "how pale it really is stays known"


def test_a_vanished_front_wins_against_a_back_with_logos() -> None:
    sheet = run(sheet_of(Receipt(ink=VANISHED, logo_back=True)), [*FIRST_STAGES, "clarify", "orientation", "order"])
    assert sheet.kept()[0].name == "side 1"
    assert "273,45" in text_of(sheet.kept()[0])


def test_a_vanished_front_wins_against_a_back_with_stronger_pale_print() -> None:
    receipt = Receipt(ink=VANISHED, back=["Byttes inden tredive dage med kvittering"] * 6, back_ink=VANISHED - 30)
    sheet = run(sheet_of(receipt), [*FIRST_STAGES, "clarify", "orientation"])
    assert [side.name for side in sheet.sides if "brought_back" in side.notes] == ["side 1"]
    assert "273,45" in text_of(sheet.sides[0])


def test_pale_small_print_on_the_back_stays_away() -> None:
    receipt = Receipt(back=["Byttes inden tredive dage med kvittering"] * 6, back_ink=VANISHED)
    sheet = run(sheet_of(receipt), FIRST_STAGES)
    assert sheet.sides[1].notes["vanished_words"] >= 10
    assert "brought_back" not in sheet.sides[1].notes
    assert sheet.sides[1].dropped


def test_empty_paper_does_not_become_grain() -> None:
    sheet = run(sheet_of(Receipt(front=[])), FIRST_STAGES)
    assert not any("brought_back" in side.notes for side in sheet.sides)
    assert all(np.median(side.image) == 255 and gray(side.image).min() > 0.5 for side in sheet.sides)


def test_grain_and_edges_are_cleaned_but_not_decimal_points() -> None:
    page = np.ones((400, 400), dtype=np.float32)
    outside = np.zeros((400, 400), dtype=np.bool_)
    outside[:, :20] = True
    page[100:130, 100:104] = 0  # a letter,
    page[128:131, 108:111] = 0  # the point behind it,
    page[300:303, 300:303] = 0  # a grain that stands alone,
    page[50:350, 21:26] = 0  # and the shadow of the edge
    clean = vanished.without_dirt(page, outside, synthetic.DPI)
    assert (clean[100:130, 100:104] == 0).all() and (clean[128:131, 108:111] == 0).all()
    assert (clean[300:303, 300:303] == 1).all() and (clean[50:350, 21:26] == 1).all()


@pytest.mark.parametrize("ink", [30, 130])
def test_print_becomes_dark_on_white(ink: int) -> None:
    sheet = run(sheet_of(Receipt(ink=ink)), ["paper", "shine_through", "tone", "blank", "clarify"])
    tone = gray(sheet.sides[0].image) * 255
    assert np.percentile(tone, 0.5) < 90
    assert np.median(tone) == 255
    assert (sheet.sides[0].notes["faded_percent"] > 50) == (ink == 130)


CLEANING = ["paper", "shine_through", "tone", "blank", "clarify"]


@pytest.mark.parametrize("tint", [(215, 205, 125), (125, 200, 215), (215, 150, 160)], ids=["yellow", "blue", "pink"])
def test_a_tinted_field_becomes_white(tint: tuple[int, int, int]) -> None:
    lines = [line for line in synthetic.FRONT if "besøget" not in line]
    page = run(sheet_of(Receipt(front=lines, tint=tint)), [*CLEANING, "trim", "orientation"], processing__languages="eng")
    image = page.sides[0].image
    assert (image.min(2) > 250).mean() > 0.9, "no grain and no colour is left, also not at the edge of the field"
    assert "273,45" in text_of(page.sides[0]), "the print is"


def test_print_on_a_grey_bar_can_be_read() -> None:
    front = [f"Vare {number}" for number in range(8)]
    side = run(sheet_of(Receipt(front=front, header=True)), CLEANING).sides[0]
    words = " ".join(word.text for word in ocr.read_words(side.image, "eng", synthetic.DPI))
    rows = slice(side.image.shape[0] - 185, side.image.shape[0] - 155)
    bar = gray(side.image)[rows, 100:-100]
    assert bar.mean() > 0.25, "the bar is grey, not black"
    assert words.count("Vare") == 8


def test_punched_holes_become_white() -> None:
    receipt = Receipt(front=[], back=synthetic.BACK, holes=2, length_mm=200)
    kept, filled = (run(sheet_of(receipt), ["paper", "tone", "blank"], paper__hole_spacing_mm=mm) for mm in (0, 80))
    assert filled.sides[0].notes["holes"] == 2
    ink = [float(sheet.sides[0].notes["ink_mm2"]) for sheet in (kept, filled)]  # type: ignore[arg-type]
    assert ink[0] > 5
    assert ink[1] < 0.5
    assert filled.sides[0].dropped and not filled.sides[1].dropped


@pytest.mark.parametrize(
    ("spots_mm", "both_sides", "expected"),
    [([50, 130], True, True), ([50, 130], False, False), ([50], True, False), ([50, 100], True, False)],
    ids=["punched", "one side only", "single", "wrong distance"],
)
def test_only_punched_holes_count(spots_mm: list[int], both_sides: bool, expected: bool) -> None:
    pages = synthetic.scan(Receipt(length_mm=180))
    for row in map(synthetic.pixels, spots_mm):
        pages[0][row : row + 40, 900:940] = synthetic.BACKGROUND
        if both_sides:
            above = row - synthetic.OFFSET_ROWS
            pages[1][above : above + 40, synthetic.WIDTH - 940 : synthetic.WIDTH - 900] = synthetic.BACKGROUND
    sheet = Sheet(1, [Side(f"side {n}", pipeline.without_filling(page)) for n, page in enumerate(pages, 1)], synthetic.DPI)
    assert ("holes" in run(sheet, ["paper"]).sides[0].notes) is expected


@pytest.mark.parametrize(("angle", "stop_mm", "expected"), [(0, 0, False), (12, 0, False), (0, 70, True), (12, 70, True)])
def test_a_scan_that_ended_too_early(angle: float, stop_mm: float, expected: bool) -> None:
    pages = synthetic.scan(Receipt(angle=angle))
    if stop_mm:
        pages = synthetic.stop_early(pages, stop_mm)
    sides = [Side(f"side {n}", pipeline.without_filling(page)) for n, page in enumerate(pages, 1)]
    assert run(Sheet(1, sides, synthetic.DPI), ["paper"]).cut_off is expected
    assert not run(Sheet(1, sides, synthetic.DPI), ["paper"], paper__end_visible="false").cut_off


def test_colours_are_kept() -> None:
    receipt = Receipt(logo_back=True)
    sheet = run(sheet_of(receipt), ["paper", "shine_through", "tone", "blank", "clarify"])
    red = sheet.sides[1].image.astype(int)
    assert ((red[:, :, 0] - red[:, :, 1]) > 100).mean() > 0.1


@pytest.mark.parametrize("angle", [0, 3, -9, 17])
def test_straightening(angle: float) -> None:
    sheet = run(sheet_of(Receipt(angle=angle)), ["paper", "tone", "clarify", "straighten"])
    assert sheet.sides[0].notes["angle"] == pytest.approx(angle, abs=0.4) or sheet.sides[0].notes["angle"] == pytest.approx(
        -angle, abs=0.4
    )
    # Straight text leaves clean rows between the lines.
    dark = (gray(sheet.sides[0].image) < 0.5).sum(1)
    top, bottom = np.flatnonzero(dark)[[0, -1]]
    assert (dark[top:bottom] == 0).mean() > 0.25


@pytest.mark.parametrize(
    ("slopes", "expected"),
    [
        ([(3.0, 1.4), (-3.2, 1.3)], [3.0, -3.2]),
        ([(25.0, 1.05), (-0.5, 1.4)], [0.5, -0.5]),
        ([(-2.0, 1.4), (-20.0, 1.05)], [-2.0, 2.0]),
        ([(0.0, 0.0), (9.0, 1.3)], [-9.0, 9.0]),
        ([(25.0, 1.05)], [25.0]),
    ],
)
def test_both_sides_are_askew_by_the_same(slopes: list[tuple[float, float]], expected: list[float]) -> None:
    assert straighten.agreed([straighten.Slope(*slope) for slope in slopes], straighten.Settings()) == expected


def test_a_back_with_slanted_print_follows_the_front() -> None:
    front, back = synthetic.scan(Receipt(angle=8, back=synthetic.BACK))
    slanted = np.full_like(back, back[0, 0])
    for start in range(-len(back), back.shape[1], 60):  # Bars at 45 degrees, as in advertisements.
        rows = np.arange(len(back))
        columns = np.clip(rows + start, 0, back.shape[1] - 12)
        for width in range(10):
            slanted[rows, columns + width] = 60
    sheet = Sheet(1, [Side("front", front), Side("back", slanted)], synthetic.DPI)
    run(sheet, ["straighten"])
    angles = [side.notes["angle"] for side in sheet.sides]
    assert abs(angles[0]) == pytest.approx(8, abs=0.4)
    assert angles[1] == -angles[0]


def test_a_page_on_its_side_is_not_turned_askew() -> None:
    """The lines are upright, so no angle in the range is right; the orientation is found later."""
    sheet = run(sheet_of(Receipt()), ["paper", "tone", "blank", "clarify", "trim"])
    sheet.sides[0].image = np.rot90(sheet.sides[0].image).copy()
    run(sheet, ["straighten"])
    assert abs(sheet.sides[0].notes["angle"]) < 5
    run(sheet, ["orientation"])
    assert "273,45" in text_of(sheet.sides[0])


def test_the_end_of_the_range_is_no_angle() -> None:
    page = run(sheet_of(Receipt()), ["paper", "tone", "blank", "clarify", "trim"]).sides[0].image
    found = [straighten.find_slope(rotate(page, angle), synthetic.DPI, straighten.Settings()) for angle in (-20, -35)]
    assert found[0].degrees == pytest.approx(20, abs=0.4)
    assert found[1] == straighten.Slope(0.0, 0.0)


def scan_with_edge(letters: int, tone: int = 220) -> np.ndarray:
    """Paper with a narrow shadow on its left, and some letters that begin right at the edge."""
    image = np.full((1500, 1000, 3), 190, np.uint8)  # 300 dpi; the background of the profile
    image[100:1400, 200:800] = tone
    image[100:1400, 188:200] = 150  # 1 mm, half of what is taken away
    for number in range(letters):
        top = 200 + 60 * number
        image[top : top + 8, 202:240] = 30
        image[top + 8 : top + 40, 218:226] = 30
    return image


@pytest.mark.parametrize(
    ("letters", "tone", "from_the_edge"),
    [(0, 220, 12), (2, 220, 12), (10, 220, 0), (18, 220, 0), (10, 120, 12)],
    ids=["no print there", "a little dirt", "letters", "letters all along", "dark paper"],
)
def test_letters_at_the_edge_are_not_cut(letters: int, tone: int, from_the_edge: int) -> None:
    found = find_paper(scan_with_edge(letters, tone), 300, CONFIG.stages["paper"])
    assert found is not None
    first = (~found.outside)[40:330].argmax(1) * found.factor
    assert np.abs(first - 200 - from_the_edge).max() <= found.factor


def test_trimming_leaves_the_margin() -> None:
    sheet = run(sheet_of(Receipt()), ["paper", "tone", "clarify", "trim"], trim__margin_mm=5)
    image = sheet.sides[0].image
    rows, columns = ink_box(image.min(2) < 200)
    margin = 5 / 25.4 * synthetic.DPI
    assert rows.start == pytest.approx(margin, abs=4)
    assert columns.start == pytest.approx(margin, abs=4)
    assert len(image) - rows.stop == pytest.approx(margin, abs=4)


def test_upside_down() -> None:
    steps = ["paper", "tone", "clarify", "trim"]
    sheet = run(sheet_of(Receipt()), steps)
    sheet.sides[0].image = sheet.sides[0].image[::-1, ::-1].copy()
    run(sheet, ["orientation"])
    assert "TOTAL" in text_of(sheet.sides[0])
    assert "273,45" in text_of(sheet.sides[0])


@pytest.mark.parametrize("quarters", [1, 3])
def test_a_page_on_its_side(quarters: int) -> None:
    sheet = run(sheet_of(Receipt()), ["paper", "tone", "blank", "clarify", "trim"])
    sheet.sides[0].image = np.rot90(sheet.sides[0].image, quarters).copy()
    run(sheet, ["orientation"])
    assert "273,45" in text_of(sheet.sides[0])


def words(clear: int, unclear: int, confidence: float) -> list[Word]:
    """A reading with some clear words and some scraps, which are never clear, whatever their confidence."""
    return [Word("Total", 80)] * clear + [Word("T|", confidence)] * unclear


@pytest.mark.parametrize(
    ("upright", "turned", "expected"),
    [
        (words(0, 20, 22), words(9, 20, 28), 180),  # very faded, as it was scanned upside down
        (words(9, 20, 28), words(0, 20, 22), 0),  # the same, the right way up
        (words(5, 20, 25), words(6, 20, 25), 0),  # cannot be told: leave it
        (words(0, 20, 20), words(3, 20, 25), 0),  # too few words to be sure
        (words(20, 5, 40), words(2, 20, 30), 0),
        (words(2, 20, 30), words(20, 5, 40), 180),
        ([], words(4, 0, 0), 0),
        ([], [], 0),
    ],
)
def test_when_a_page_is_turned(upright: list[Word], turned: list[Word], expected: int) -> None:
    settings_ = CONFIG.stages["orientation"]
    assert orientation.choose({0: upright, 180: turned}, settings_)[0] == expected


@pytest.mark.parametrize(
    ("upright", "turned", "expected"),
    [
        (words(2, 200, 60), words(0, 40, 60), True),  # scraps of the lines of a table, read with confidence
        (words(1, 18, 62), [], True),
        (words(9, 4, 40), words(3, 12, 35), False),  # a back with few words
        (words(20, 5, 40), words(0, 200, 60), False),
        (words(3, 20, 30), words(3, 20, 30), True),
        ([], [], True),
    ],
)
def test_when_a_page_may_lie_on_its_side(upright: list[Word], turned: list[Word], expected: bool) -> None:
    assert orientation.is_unclear([upright, turned], CONFIG.stages["orientation"]) == expected


@pytest.mark.parametrize(
    ("upright", "sideways", "expected"),
    [
        (words(0, 40, 59), words(74, 140, 50), 90),  # hardly a better average, but many more clear words
        (words(8, 8, 25), words(0, 40, 63), 0),  # a better average, but nothing clear
        (words(12, 30, 40), words(12, 30, 45), 0),
    ],
)
def test_when_a_page_is_turned_from_its_side(upright: list[Word], sideways: list[Word], expected: int) -> None:
    readings = {0: upright, 90: sideways, 180: [], 270: []}
    assert orientation.choose(readings, CONFIG.stages["orientation"])[0] == expected


def test_the_side_with_the_amounts_comes_first() -> None:
    receipt = Receipt(front=synthetic.BACK, back=list(synthetic.FRONT))
    sheet = run(sheet_of(receipt), ["paper", "tone", "clarify", "trim", "orientation", "order"])
    assert "TOTAL" in text_of(sheet.sides[0])
    again = run(sheet_of(Receipt(back=synthetic.BACK)), ["paper", "tone", "clarify", "trim", "orientation", "order"])
    assert "TOTAL" in text_of(again.sides[0])


def test_a_number_that_the_back_repeats_counts_once() -> None:
    def printed(text: str) -> list[Word]:
        return [Word(word, 90) for word in text.split()]

    back = printed("www.example.org Tlf. 1234 5678 " * 3)
    front = printed("2026-12-24 12:34 KØB DKK TERM: 11112222-333444 5556667 NR:0005556667 ATC:99999 8889990")
    assert order.digits(back) == 8
    assert order.second_is_front(back, front, CONFIG.stages["order"])
    assert not order.second_is_front(front, back, CONFIG.stages["order"])


def test_a_back_with_logos_is_left_out() -> None:
    names = [name for name in CONFIG.processing.stages]
    sheet = run(sheet_of(Receipt(logo_back=True)), names)
    assert len(sheet.kept()) == 1
    assert "TOTAL" in text_of(sheet.kept()[0])


def test_a_back_with_text_is_kept() -> None:
    names = [name for name in CONFIG.processing.stages]
    assert len(run(sheet_of(Receipt(back=synthetic.BACK)), names).kept()) == 2


def test_shadow_of_the_paper_edge() -> None:
    page = np.asarray(synthetic.draw(synthetic.FRONT, Receipt())).copy()
    page[page > 200] = 255
    page = np.pad(page, ((60, 60), (300, 300), (0, 0)), constant_values=255)
    clean = page.copy()
    page[40:44, 300:1200] = 120
    sheet = run(Sheet(1, [Side("side 1", page)], 300), ["edge_shadow"])
    assert np.array_equal(sheet.sides[0].image[80:], clean[80:])
    assert sheet.sides[0].image[38:46].min() == 255


@pytest.mark.parametrize("name", stages.names())
def test_tiny_and_empty_images(name: str) -> None:
    for shape in ((1, 1, 3), (3, 2000, 3), (2000, 3, 3), (40, 40, 3)):
        for tone in (0, 255):
            sheet = Sheet(1, [Side(f"side {n}", np.full(shape, tone, np.uint8)) for n in (1, 2)], 300)
            run(sheet, [name])


def test_a_page_reads_right_in_the_end() -> None:
    receipt = Receipt(angle=7, shine=0.2, ink=120, back=synthetic.BACK)
    sheet = sheet_of(receipt)
    pipeline.process(sheet, CONFIG)
    text = text_of(sheet.kept()[0])
    for expected in ("NORDLYS", "Storegade", "189,95", "24,50", "59,00", "273,45", "54,69", "24-12-2026"):
        assert expected in text
    assert "tilbage" in text_of(sheet.kept()[1])


def test_words_from_text_recognition() -> None:
    image = Image.new("RGB", (800, 200), "white")
    words = ocr.read_words(np.asarray(image), "eng", 300)
    assert words == [] or all(isinstance(word, Word) for word in words)


def test_the_natural_image_stays_in_step() -> None:
    """Every stage that turns or cuts the page does the same to the image with the scanner's own tones."""
    sheet = sheet_of(Receipt(angle=5, ink=110, back=synthetic.BACK, shine=0.15))
    pipeline.process(sheet, CONFIG)
    assert len(sheet.kept()) == 2
    for side in sheet.kept():
        assert side.natural.shape == side.image.shape
        assert side.original is side.natural, "one image, changed once"
        clean, natural = gray(side.image), gray(side.natural)
        ink = clean < 0.6
        assert natural[ink].mean() > clean[ink].mean() + 0.1, "only the clean page was made darker"
        assert natural[ink].mean() < natural[~ink].mean() - 0.2, "print is in the same places in both"
