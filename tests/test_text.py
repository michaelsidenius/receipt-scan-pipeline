"""What becomes of the text on a receipt: values, answers of models, checks, and the text in the PDF."""

from __future__ import annotations

import datetime
import io
import json
import re
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pikepdf
import pytest

from receiptscan import pdf
from receiptscan.settings import Text
from receiptscan.text import answers, checks, keywords, layer, values
from receiptscan.text.model import Details, Item, PageText, ReadError, Reading, Span

TODAY = datetime.date(2026, 12, 27)
RATES = Text().tax_rates


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("21 10 25", "2025-10-21"),
        ("417   2  135   23 05 25  10:11", "2025-05-23"),
        ("2025-03-07 08:15", "2025-03-07"),
        ("29-07-23 11:45", "2023-07-29"),
        ("le 12/06/25 a 16:20:10", "2025-06-12"),
        ("05.02.2025", "2025-02-05"),
        ("Dato:31-12-2025 19:53", "2025-12-31"),
        ("Date:2025-12-31", "2025-12-31"),
        ("10:11-12-25", None),
        ("19 Oct'25 17:08", "2025-10-19"),
        ("11. april 2023 09:10:11", "2023-04-11"),
        ("9th August 2025", "2025-08-09"),
        ("3 déc. 2025", "2025-12-03"),
        ("1? 12 26", None),
        ("31 02 26", None),
        ("20250523/417/21/35", None),
        ("", None),
        (None, None),
    ],
)
def test_dates(printed: str | None, expected: str | None) -> None:
    found = values.date(printed)
    assert (found.isoformat() if found else None) == expected


@pytest.mark.parametrize(
    ("printed", "currency", "expected"),
    [
        ("24/05/17", "HUF", "2024-05-17"),
        ("24.05.17. 9:15", "HUF", "2024-05-17"),
        ("2024.05.17.", "HUF", "2024-05-17"),
        ("17.05.2024", "HUF", "2024-05-17"),
        ("24/05/17", "EUR", "2017-05-24"),
        ("24/05/17", None, "2017-05-24"),
    ],
)
def test_the_year_comes_first_where_people_write_it_so(printed: str, currency: str | None, expected: str) -> None:
    found = values.date(printed, currency)
    assert found is not None
    assert found.isoformat() == expected


def test_a_date_with_the_year_first_is_found_in_the_text() -> None:
    answer = '{"merchant": "Kis Bolt", "date_printed": "24/05/17", "currency": "HUF", "items": [], "total": 1200}'
    details = answers.details(answer)
    page = PageText((Span("24/05/17", (0, 0, 9, 9)), Span("1 200 Ft", (0, 9, 9, 18))))
    assert details.date == datetime.date(2024, 5, 17)
    assert checks.check(details, [page], TODAY, RATES, 30) == ()


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("9:05", "09:05"),
        ("18.45", "18:45"),
        ("12:07:29", "12:07"),
        ("23.05.25 16:07:00", "16:07"),
        ("23.05.25", None),
        ("", None),
    ],
)
def test_times(printed: str, expected: str | None) -> None:
    assert values.time(printed) == expected


def test_amounts() -> None:
    text = "1.234,50  1,405.00  40,00-  €3,20  1 276,00  5.60 (3)  Tlf. 12 34 56 78  1.000 kr."
    assert values.amounts(text) == {Decimal(x) for x in ("1234.50", "1405.00", "40.00", "3.20", "276.00", "1276.00", "5.60")}


def span(text: str, left: float, top: float, right: float = 0.0, height: float = 0.02) -> Span:
    return Span(text, (left, top, right or left + 0.2, top + height))


def test_pieces_become_lines() -> None:
    page = PageText(
        (span("40,00-", 0.8, 0.305), span("TOTAL", 0.1, 0.5), span("RABAT", 0.1, 0.3), span("400,00", 0.8, 0.505))
    )
    assert page.text() == "RABAT  40,00-\nTOTAL  400,00"


def line(text: str, top: int = 100) -> dict[str, object]:
    return {"bbox_2d": [100, top, 500, top + 20], "text": text}


def test_a_good_answer() -> None:
    page = answers.page_text(json.dumps({"lines": [line("Tak for besøget"), line("æ\nø\u0007å", 200)]}), True)
    assert page.text() == "Tak for besøget\næ ø å"
    assert page.spans[0].box == (0.1, 0.1, 0.5, 0.12)
    assert page.complete


def test_a_damaged_answer_gives_what_is_good() -> None:
    good = json.dumps(line("TOTAL 1,00"))
    bad = ['{"bbox_2d": [5, 5, 5, 5], "text": "no size"}', '{"bbox_2d": "x", "text": "no place"}', '{"text": 7}']
    page = answers.page_text('{"lines": [' + ",".join([good, *bad]) + ', {"bbox_2d": [1, 2, 3', False)
    assert page.text() == "TOTAL 1,00"
    assert not page.complete
    with pytest.raises(ReadError):
        answers.page_text("I cannot help with that.", True)


@pytest.mark.parametrize("piece", ["li", "0", "- ", "? "])
def test_endless_repetitions_are_cut(piece: str) -> None:
    page = answers.page_text(json.dumps({"lines": [line("Bon " + piece * 40)]}), True)
    assert len(page.text()) < 15


def test_prices_with_equal_digits_are_no_repetition() -> None:
    assert (
        answers.page_text(json.dumps({"lines": [line("A0000000031010 TVR:0000000000")]}), True)
        .text()
        .endswith(":0000000000")
    )


def test_details() -> None:
    data = {
        "merchant": "  Nordlys Boghandel ",
        "date_printed": "24-12-26",
        "time": "12.34",
        "currency": "dkk",
        "items": [{"text": "Roman", "amount": 189.95}, {"text": "Rabat", "amount": -10}, "nonsense"],
        "total": 179.95,
        "vat": 35.99,
    }
    found = answers.details("```json\n" + json.dumps(data) + "\n```")
    assert found.merchant == "Nordlys Boghandel"
    assert (found.date, found.time, found.currency) == (datetime.date(2026, 12, 24), "12:34", "DKK")
    assert [item.amount for item in found.items] == [Decimal("189.95"), Decimal("-10.00")]
    assert (found.total, found.vat) == (Decimal("179.95"), Decimal("35.99"))


@pytest.mark.parametrize("answer", ["", "[]", '{"total": 1', "null"])
def test_details_that_are_none(answer: str) -> None:
    with pytest.raises(ReadError):
        answers.details(answer)


def test_details_of_the_wrong_kind_are_left_out() -> None:
    found = answers.details(
        '{"total": "12,00", "vat": NaN, "items": 3, "currency": "kroner", "date_printed": 5, "merchant": ""}'
    )
    assert found == Details()


# --- checks ------------------------------------------------------------------

RECEIPT = PageText((span("TOTAL", 0.1, 0.1), span("400,00", 0.8, 0.1), span("21 10 26  09:20", 0.1, 0.3)))


def details(**changes: object) -> Details:
    usual: dict[str, object] = {
        "date": datetime.date(2026, 10, 21),
        "items": (Item("Tap", Decimal("440.00")), Item("Rabat", Decimal("-40.00"))),
        "total": Decimal("400.00"),
        "vat": Decimal("80.00"),
    }
    return Details(**{**usual, **changes})  # type: ignore[arg-type]


def doubts(found: Details, page: PageText = RECEIPT) -> dict[str, str]:
    return {doubt.detail: doubt.reason for doubt in checks.check(found, [page], TODAY, RATES, 15)}


def test_a_receipt_without_doubts() -> None:
    assert doubts(details()) == {}


def test_a_refund_without_doubts() -> None:
    back = keywords.as_refund(details())
    assert (back.total, back.vat, back.items[0].amount) == (Decimal("-400.00"), Decimal("-80.00"), Decimal("-440.00"))
    assert keywords.as_refund(back) is back, "the model has seen it already"
    assert keywords.as_refund(details(total=None)).vat == Decimal("80.00")
    assert doubts(back) == {}
    assert doubts(keywords.as_refund(details(vat=Decimal("83.00")))) == {"vat": checks.NO_SUCH_RATE}


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["RETUR"], True),
        (["Holt Bakery  * Refund *"], True),
        (["RETUR 12,00"], False),
        (["Penge gives kun retur mod bon"], False),
        (["RETURN TO HOLT"], False),
        ([], False),
    ],
)
def test_refunds(lines: list[str], expected: bool) -> None:
    spans = [
        span(part, 0.1 + 0.4 * column, 0.1 * row)
        for row, line in enumerate(lines, 1)
        for column, part in enumerate(line.split("  "))
    ]
    assert keywords.is_refund([PageText(tuple(spans))], Text().refund_words) is expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["2026-03-02", "RETUR  DKK  400,00"], True),
        (["* Retur: DKK 400,00"], True),
        (["RETUR  DKK  12,00", "KØB  DKK  400,00"], False),
        (["Total  400,00", "Kontant  800,00", "Retur  400,00"], False),
        (["Ingen retur  400,00"], False),
    ],
    ids=["card slip", "one piece of text", "bottles", "change as much as the total", "in a sentence"],
)
def test_a_refund_in_front_of_the_total(lines: list[str], expected: bool) -> None:
    spans = [
        span(part, 0.1 + 0.3 * column, 0.1 * row)
        for row, line in enumerate(lines, 1)
        for column, part in enumerate(line.split("  "))
    ]
    page = PageText(tuple(spans))
    assert keywords.is_refund([page], Text().refund_words, Decimal("400.00")) is expected
    assert not keywords.is_refund([page], Text().refund_words)


def test_a_word_beside_a_number_is_no_refund() -> None:
    page = PageText((span("Retur", 0.1, 0.1), span("0,00", 0.8, 0.1)))
    assert not keywords.is_refund([page], Text().refund_words)


@pytest.mark.parametrize(
    ("label", "amount", "expected"),
    [
        ("Drikkepenge", "100,00", "100.00"),
        ("TIP:", "12.50", "12.50"),
        ("Tip", "", "0"),
        ("Tipperary", "100,00", "0"),
        ("Tip 10,00 20,00", "30,00", "0"),
    ],
)
def test_tips(label: str, amount: str, expected: str) -> None:
    page = PageText(tuple(span(text, x, 0.1) for text, x in ((label, 0.1), (amount, 0.8)) if text))
    assert keywords.tip([page], Text().tip_words) == Decimal(expected)
    assert keywords.tip([page], ()) == 0


def test_a_tip_is_neither_an_item_nor_taxed() -> None:
    tip, found = Decimal("100.00"), details(total=Decimal("500.00"))
    page = PageText((*RECEIPT.spans, span("500,00", 0.8, 0.5)))
    assert set(doubts(found, page)) == {"items", "vat"}
    assert checks.check(found, [page], TODAY, RATES, 15, tip=tip) == ()


def test_a_reading_is_read_back() -> None:
    doubtful = checks.check(details(date=None), [RECEIPT], TODAY, RATES, 15)
    for found in (details(), details(date=None, vat=None, items=(Item("Tap", None),)), None):
        saved = json.loads(
            json.dumps(Reading("ai", (RECEIPT, PageText((), False)), found, doubtful, {"tokens": 3}).as_data())
        )
        reading = Reading.from_data(saved)
        assert (reading.details, reading.doubts) == (found, doubtful)
        assert [page.complete for page in reading.pages] == [True, False]
        assert reading.as_data() == saved


@pytest.mark.parametrize("wrong", [{}, {"details": 3}, {"details": None, "pages": [3]}, []])
def test_something_else_is_not_read_back(wrong: object) -> None:
    with pytest.raises(ReadError, match="not a saved reading"):
        Reading.from_data(wrong)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"total": None}, {"total": checks.MISSING}),
        (
            {"total": Decimal("409.00")},
            {"total": checks.NOT_IN_TEXT, "items": checks.DOES_NOT_ADD_UP, "vat": checks.NO_SUCH_RATE},
        ),
        ({"vat": Decimal("83.00")}, {"vat": checks.NO_SUCH_RATE}),
        ({"vat": Decimal("400.00")}, {"vat": checks.NO_SUCH_RATE}),
        ({"vat": None, "items": ()}, {}),
        ({"items": (Item("Tap", Decimal("120.00")),)}, {"items": checks.DOES_NOT_ADD_UP}),
        ({"items": (Item("Tap", None),)}, {}),
        ({"items": (Item("Tap", Decimal("200.00")), Item("Rør", Decimal("120.00")))}, {}),  # without tax, as on invoices
        ({"items": (Item("Tap", Decimal("320.00")),), "vat": None}, {"items": checks.DOES_NOT_ADD_UP}),
        ({"date": None}, {"date": checks.MISSING}),
        ({"date": datetime.date(2026, 10, 22)}, {"date": checks.NOT_IN_TEXT}),
        ({"date": datetime.date(2027, 10, 21)}, {"date": checks.IN_THE_FUTURE}),
        ({"date": datetime.date(1926, 10, 21)}, {"date": checks.TOO_OLD}),
    ],
)
def test_doubts(changes: dict[str, object], expected: dict[str, str]) -> None:
    assert doubts(details(**changes)) == expected


def test_a_leaflet_has_no_doubts() -> None:
    assert doubts(Details(merchant="Museum"), PageText((span("OPEN 10-17, call 12 34 56 78", 0.1, 0.1),))) == {}
    assert doubts(Details(merchant="Museum"), PageText((span("Coffee 25,00", 0.1, 0.1),))) != {}


def test_a_total_that_the_items_make_needs_no_text() -> None:
    assert "total" not in doubts(details(), PageText(()))


def test_a_single_item_does_not_prove_the_total() -> None:
    one = details(items=(Item("KØB", Decimal("400.00")),))
    assert doubts(one, PageText((span("KØB 480,00", 0.1, 0.1), span("21 10 26", 0.1, 0.3)))) == {"total": checks.NOT_IN_TEXT}
    assert doubts(one) == {}


@pytest.mark.parametrize("printed", ["ISK 1.960", "1.960kr", "1,960", "1960"])
def test_thousands_without_decimals(printed: str) -> None:
    page = PageText((span(printed, 0.1, 0.1),))
    assert "total" not in doubts(details(total=Decimal("1960.00"), items=(), vat=None), page)
    assert "total" in doubts(details(total=Decimal("960.00"), items=(), vat=None), page)


@pytest.mark.parametrize(
    ("currency", "total", "expected"),
    [
        ("ISK", "6.640", "6640"),
        ("isk", "6.64", "6640"),
        ("JPY", "490", "490"),
        ("EUR", "6.64", "6.64"),
        ("ISK", "NaN", None),
    ],
)
def test_currencies_without_cents(currency: str, total: str, expected: str | None) -> None:
    found = answers.details(
        f'{{"currency": "{currency}", "total": {total}, "items": [{{"text": "Tap", "amount": {total}}}]}}'
    )
    wanted = Decimal(expected) if expected else None
    assert (found.total, found.items[0].amount) == (wanted, wanted)


def test_a_space_can_stand_between_thousands_or_after_a_quantity() -> None:
    assert values.whole_amounts("1 960") == {1, 960, 1960}


def test_a_cash_machine_prints_whole_amounts() -> None:
    page = PageText((span("WITHDRAWAL 200 EUR", 0.1, 0.1),))
    assert "total" not in doubts(details(total=Decimal("200.00"), items=(), vat=None), page)


# --- the text in the PDF -----------------------------------------------------


def make_pdf(pages: int) -> bytes:
    image = np.full((600, 400, 3), 255, np.uint8)
    image[100:120, 50:300] = 0
    return pdf.make_pdf([(image, 300)] * pages, 90, "test", None)


WORDS = "Kød & ØL (50%) \\ € \u2019 日本"


def written(data: bytes) -> list[list[str]]:
    """The texts in the content of each page."""
    found = []
    with pikepdf.open(io.BytesIO(data)) as file:
        for page in file.pages:
            page.contents_coalesce()
            content = page.Contents.read_bytes()
            found.append(
                [bytes.fromhex(code.decode()).decode("utf-16-be") for code in re.findall(rb"<([0-9a-f]*)> Tj", content)]
            )
    return found


def test_text_is_put_over_the_right_page() -> None:
    before = make_pdf(3)
    texts = [
        PageText((span(WORDS, 0.1, 0.2), span("3,20", 0.8, 0.2, 0.95))),
        PageText(()),
        PageText((span("\U0001f6d2-", 0.1, 0.9),)),
    ]
    after = layer.add_text(before, texts)
    assert written(after) == [[WORDS + " ", "3,20"], [], ["?-"]]
    with pytest.raises(ValueError, match="3"):
        layer.add_text(before, texts[:1])


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs pdftotext")
def test_other_programs_find_the_text(tmp_path: Path) -> None:
    file = tmp_path / "-a 'b'.pdf"
    file.write_bytes(layer.add_text(make_pdf(1), [PageText((span(WORDS, 0.1, 0.2, 0.7), span("3,20", 0.8, 0.2, 0.95)))]))
    done = subprocess.run(["pdftotext", "-layout", "--", str(file), "-"], capture_output=True, text=True, check=True)
    assert " ".join(done.stdout.split()) == f"{WORDS} 3,20"


def test_the_data_can_be_kept() -> None:
    reading = Reading("ai", (RECEIPT,), details(), checks.check(details(date=None), [RECEIPT], TODAY, RATES, 15))
    data = json.loads(json.dumps(reading.as_data()))
    assert data["details"]["total"] == "400.00"
    assert data["details"]["date"] == "2026-10-21"
    assert data["doubts"] == [{"detail": "date", "reason": "missing"}]
    assert data["pages"][0]["text"].startswith("TOTAL  400,00")


def test_readings_are_compared_with_the_truth(tmp_path: Path) -> None:
    """The tool for choosing between models."""
    found = Reading("ai", (RECEIPT,), details(merchant="TAPS & CO"), (), {"seconds": 2.5})
    (tmp_path / "a.text.json").write_text(json.dumps(found.as_data()), encoding="utf-8")
    truth = tmp_path / "truth.json"
    values_of_a = {
        "date": "2026-10-21",
        "total": "400.00",
        "vat": "80.80",
        "merchant": "taps",
        "amounts": ["400.00", "1.00"],
    }
    truth.write_text(json.dumps({"a": values_of_a, "b": {"total": None}}), encoding="utf-8")
    tool = Path(__file__).resolve().parent.parent / "tools" / "score_readings.py"
    done = subprocess.run([sys.executable, tool, truth, tmp_path], capture_output=True, text=True, check=True)
    said = " ".join(done.stdout.split())
    assert "1 receipts, 2.5 seconds each date 1 of 1 total 1 of 1 vat 0 of 1 merchant 1 of 1" in said
    assert "amounts in the text 1 of 2" in said
    assert "wrong without a doubt: a: vat is 80.80, not 80.00" in said
    assert "not there: b" in said
