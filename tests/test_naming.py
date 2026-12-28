"""What the finished files are called, also when a receipt says strange things."""

from __future__ import annotations

import datetime
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from receiptscan import cli, naming, pdf, renaming
from receiptscan.settings import Config, ConfigError, Pdf
from receiptscan.text.model import Details, Doubt, PageText, ReadError, Reading, Span

Configure = Callable[..., Config]

SCAN = "20261224_183000"
WISH = Pdf(name="{date}-{merchant}", no_date="undated", no_merchant="receipt")
STRANGE = "Køb & \"Sælg\" 'nu' <a> $HOME * \\ + {id} %s"


def reading(merchant: str | None = "HOLT BAKERY", date: str | None = "2026-12-23", doubt: str = "") -> Reading:
    details = Details(merchant=merchant, date=datetime.date.fromisoformat(date) if date else None)
    page = PageText((Span("HOLT BAKERY", (0.1, 0.1, 0.5, 0.2)),))
    return Reading("ai", (page,), details, (Doubt(doubt, "missing"),) if doubt else ())


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (reading(), "2026-12-23-Holt Bakery"),
        (reading(date=None), "undated-Holt Bakery"),
        (reading(doubt="date"), "undated-Holt Bakery"),
        (reading(doubt="total"), "2026-12-23-Holt Bakery"),
        (reading(merchant=None), "2026-12-23-receipt"),
        (reading(merchant="?*"), "2026-12-23-receipt"),
        (reading(merchant=None, date=None), f"receipt_{SCAN}"),
        (Reading("tesseract", ()), f"receipt_{SCAN}"),
        (None, f"receipt_{SCAN}"),
    ],
)
def test_names(found: Reading | None, expected: str) -> None:
    assert naming.file_name(WISH, SCAN, found) == expected


@pytest.mark.parametrize(
    ("merchant", "line", "expected"),
    [
        (None, "holt&bakery", "Holt & Bakery"),
        (None, "  * HOLT & BAKERY *", "Holt & Bakery"),
        (None, "Holt & Bakery thanks you", "receipt"),
        ("Nordlys", "holt&bakery", "Nordlys"),
    ],
    ids=["alone on a line", "decorated", "in a sentence", "the model knows better"],
)
def test_a_known_shop_that_the_model_missed(merchant: str | None, line: str, expected: str) -> None:
    page = PageText((Span("Total 12,00", (0.1, 0.1, 0.5, 0.2)), Span(line, (0.1, 0.8, 0.5, 0.9))))
    found = Reading("ai", (page,), Details(merchant=merchant, date=datetime.date(2026, 12, 23)), ())
    wish = Pdf(name=WISH.name, no_date=WISH.no_date, no_merchant=WISH.no_merchant, merchants=("Nord", "Holt & Bakery"))
    assert naming.file_name(wish, SCAN, found) == f"2026-12-23-{expected}"


def test_a_name_without_the_text_is_as_before() -> None:
    assert naming.file_name(Pdf(), SCAN, reading()) == f"receipt_{SCAN}"
    assert naming.file_name(Pdf(name="{id} {merchant}"), SCAN, reading()) == f"{SCAN} Holt Bakery"


def test_a_shop_cannot_fill_in_the_template() -> None:
    assert naming.file_name(WISH, SCAN, reading(merchant="{id}{date}")) == "2026-12-23-{id}{date}"


@pytest.mark.parametrize(
    ("merchant", "expected"),
    [
        ("NORDLYS BOGHANDEL", "Nordlys Boghandel"),
        ("ÆBLEHAVENS GRØNT & BRØD", "Æblehavens Grønt & Brød"),
        ("ABC", "ABC"),
        ("Holt bakery", "Holt bakery"),
        ("Holt A/S", "Holt AS"),
        ("Holt/Nordlys", "Holt - Nordlys"),
        ("../../etc/passwd", "etc - passwd"),
        ("/", None),
        ("..", None),
        ("-rf Holt", "rf Holt"),
        ("Holt\n\x1b[31mBakery\u202e", "Holt [31mBakery"),
        ("  Holt   Bakery.  ", "Holt Bakery"),
        (STRANGE, "Køb & Sælg 'nu' a $HOME - + {id} %s"),
        ("", None),
        (None, None),
    ],
)
def test_shops(merchant: str | None, expected: str | None) -> None:
    assert naming.shop(merchant) == expected


@pytest.mark.parametrize("letter", ["a", "ø", "漢", "😀"])
def test_long_names_fit(letter: str) -> None:
    name = naming.shop(letter * 500)
    assert name is not None
    assert set(name) == {letter}
    assert 100 < len(name.encode()) <= naming.LONGEST


@pytest.mark.parametrize(
    ("merchant", "expected"),
    [
        ("HOLT BAKERY NORTH", "Holt Bakery"),
        ("holt-bakery ltd.", "Holt Bakery"),
        ("Holt & Bakery", "Holt Bakery"),
        ("Holt Butcher", "Holt Butcher"),
        ("Bakery Holt", "Bakery Holt"),
        ("Leinholt Bakery", "Leinholt Bakery"),
        ("Tea&Tar TOWN", "Tea & Tar"),
    ],
)
def test_known_shops(merchant: str, expected: str) -> None:
    assert naming.shop(merchant, ["Holt Bakery", "Tea & Tar", "&"]) == expected


# --- files that were delivered before ------------------------------------------


@pytest.fixture
def delivered(base: Path) -> Path:
    """A PDF with the name of its scan, and what was read from it in the archive."""
    path = base / "output" / f"receipt_{SCAN}.pdf"
    page = np.full((50, 40, 3), 255, np.uint8)
    path.write_bytes(pdf.make_pdf([(page, 100)], 80, SCAN, None))
    save(base, reading())
    return path


def save(base: Path, found: Reading, scan: str = SCAN) -> None:
    (base / "archive" / f"receipt_{scan}.text.json").write_text(json.dumps(found.as_data()), encoding="utf-8")


@pytest.fixture
def config(configure: Configure) -> Config:
    return configure(pdf__name="{date}-{merchant}")


def test_a_new_name(delivered: Path, config: Config) -> None:
    contents = delivered.read_bytes()
    wanted = delivered.with_name("2026-12-23-Holt Bakery.pdf")
    # The date is not in the text of the page, and the text is examined again.
    dated = delivered.with_name("undated-Holt Bakery.pdf")
    assert renaming.rename(delivered, config, dry_run=True) == dated
    assert delivered.exists()
    assert renaming.rename(delivered, config) == dated
    assert dated.read_bytes() == contents
    assert not delivered.exists()
    assert not wanted.exists()
    assert renaming.rename(dated, config) == dated, "it has the right name already"


def test_a_taken_name(delivered: Path, config: Config) -> None:
    other = delivered.with_name("undated-Holt Bakery.pdf")
    other.write_bytes(b"another receipt")
    new = renaming.rename(delivered, config)
    assert new.name == "undated-Holt Bakery_2.pdf"
    assert other.read_bytes() == b"another receipt"
    assert renaming.rename(new, config) == new


def test_what_cannot_be_renamed(delivered: Path, config: Config, configure: Configure, base: Path) -> None:
    text = base / "archive" / f"receipt_{SCAN}.text.json"
    text.write_text('{"reader": "ai"}', encoding="utf-8")
    with pytest.raises(ReadError, match="not a saved reading"):
        renaming.rename(delivered, config)
    text.unlink()
    with pytest.raises(ReadError, match="no text of it"):
        renaming.rename(delivered, config)
    strange = delivered.with_name("strange.pdf")
    strange.write_bytes(b"no PDF")
    with pytest.raises(ReadError):
        renaming.rename(strange, config)
    page = np.full((50, 40, 3), 255, np.uint8)
    strange.write_bytes(pdf.make_pdf([(page, 100)], 80, "../../a title", None))
    with pytest.raises(ReadError, match="not a PDF of a scan"):
        renaming.rename(strange, config)
    with pytest.raises(ConfigError, match="archive"):
        renaming.rename(delivered, configure(folders__archive='""'))
    assert delivered.exists()


def test_the_command(
    delivered: Path, configure: Configure, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    configure()
    options = ["--set", "pdf.name={merchant} {date}", "--set", "pdf.no_date=uden dato", "rename"]
    assert cli.main([*options, "--dry-run", str(delivered)]) == 0
    assert capsys.readouterr().out == f"{delivered.name} -> Holt Bakery uden dato.pdf\n"
    assert delivered.exists()
    assert cli.main([*options, str(delivered.with_name("none.pdf")), str(delivered)]) == 1, "one of two failed"
    assert "none.pdf" in caplog.text
    (new,) = delivered.parent.iterdir()
    assert new.name == "Holt Bakery uden dato.pdf"
