"""The untouched page: as a layer in the PDF, and as a PDF of its own."""

from __future__ import annotations

import io
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pikepdf
import pytest
from PIL import Image

import synthetic
from conftest import FakeScanner
from receiptscan import cli, files, originals, pdf, workflow
from receiptscan.model import Pixels
from receiptscan.settings import Config, ConfigError
from receiptscan.text import layer
from receiptscan.text.model import Page, PageText, Span
from synthetic import Receipt

Configure = Callable[..., Config]
TITLE = "Køb & 'salg' (1) \\ €"
CLEAN, PAPER = 255, (200, 180, 160)


def page(height: int = 300, original: bool = True) -> Page:
    """White after the cleaning, brownish before it."""
    clean = np.full((height, 200, 3), CLEAN, np.uint8)
    natural = np.full((height, 200, 3), PAPER, np.uint8)
    return Page(clean, natural, 100, natural if original else None)


def with_layer(pages: list[Page], config: Config) -> bytes:
    data = pdf.make_pdf([(one.image, one.dpi) for one in pages], 90, "20261224_183000", None)
    return originals.add_layer(data, pages, config.pdf)


def layer_image(one: pikepdf.Page) -> Pixels:
    """The image in the layer of a page."""
    return np.asarray(pikepdf.PdfImage(one.images[originals.IMAGE_NAME]).as_pil_image().convert("RGB"))


@pytest.fixture
def config(configure: Configure) -> Config:
    return configure(pdf__original_layer="true", pdf__original_title=TITLE, processing__languages="eng")


def test_the_layer_is_hidden_and_has_a_name(config: Config) -> None:
    data = with_layer([page(), page(400, original=False), page(500)], config)
    with pikepdf.open(io.BytesIO(data)) as document:
        (group,) = document.Root.OCProperties.OCGs
        assert str(group.Name) == TITLE
        assert [one.objgen for one in document.Root.OCProperties.D.OFF] == [group.objgen], "hidden at first"
        assert [one.objgen for one in document.Root.OCProperties.D.Order] == [group.objgen], "viewers list it"
        assert document.pdf_version >= "1.5"
        assert [originals.IMAGE_NAME in one.images for one in document.pages] == [True, False, True]
        for number, height in ((0, 300), (2, 500)):
            image = document.pages[number].images[originals.IMAGE_NAME]
            assert image.OC.objgen == group.objgen
            shown = layer_image(document.pages[number])
            assert shown.shape == (height, 200, 3)
            assert np.abs(shown.astype(int) - PAPER).max() <= 3, "the colours of the paper"


def test_the_layer_needs_the_right_pages(config: Config) -> None:
    data = pdf.make_pdf([(page().image, 100)], 90, "test", None)
    with pytest.raises(ValueError, match="2 pages"):
        originals.add_layer(data, [page(), page()], config.pdf)


def rendered(data: bytes, folder: Path) -> Image.Image:
    """The first page as poppler shows it."""
    file = folder / "-a 'b'.pdf"
    file.write_bytes(data)
    done = subprocess.run(["pdftoppm", "-r", "50", "-singlefile", "--", str(file)], capture_output=True, check=True)
    return Image.open(io.BytesIO(done.stdout)).convert("RGB")


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="needs pdftoppm")
def test_other_programs_show_it_only_when_it_is_turned_on(config: Config, tmp_path: Path) -> None:
    text = PageText((Span("TOTAL", (0.1, 0.1, 0.5, 0.2)),))
    data = layer.add_text(with_layer([page()], config), [text])
    assert rendered(data, tmp_path).getpixel((50, 75)) == (CLEAN, CLEAN, CLEAN)
    with pikepdf.open(io.BytesIO(data)) as document:
        settings = document.Root.OCProperties.D
        settings.ON = settings.OFF
        del settings.OFF
        turned_on = io.BytesIO()
        document.save(turned_on)
    image = np.asarray(rendered(turned_on.getvalue(), tmp_path)).astype(int)
    assert np.abs(image[2:-2, 2:-2] - PAPER).max() <= 4, "over the whole page"


def test_the_layer_of_a_scan(base: Path, scanner: FakeScanner, config: Config) -> None:
    scanner.feed(Receipt(angle=4, back=synthetic.BACK))
    assert workflow.scan(config) is not None
    assert workflow.process_pending(config)
    (delivered,) = (base / "output").iterdir()
    with pikepdf.open(delivered) as document:
        assert len(document.pages) == 2
        for one in document.pages:
            original = one.images[originals.IMAGE_NAME]
            (clean,) = (image for name, image in one.images.items() if name != originals.IMAGE_NAME)
            assert (clean.Width, clean.Height) == (original.Width, original.Height)
            cleaned = np.asarray(pikepdf.PdfImage(clean).as_pil_image().convert("L")).astype(int)
            untouched = layer_image(one).astype(int).mean(2)
            assert untouched[cleaned < 60].mean() < untouched[cleaned > 250].mean() - 60, "print is in the same places"


def test_a_pdf_with_the_layer_can_be_read_again(config: Config, tmp_path: Path) -> None:
    file = tmp_path / "with layer.pdf"
    file.write_bytes(with_layer([page()], config))
    (found,) = files.load(file, config).pages
    assert found.image.min() > 250, "the page, not what is hidden behind its layer"


@pytest.fixture
def scanned(base: Path, scanner: FakeScanner, configure: Configure) -> Path:
    """The finished PDF of a receipt with a wide white margin, under a name of its own."""
    config = configure(processing__languages="eng")
    scanner.feed(Receipt(angle=4))
    assert workflow.scan(config) is not None
    assert workflow.process_pending(config)
    (delivered,) = (base / "output").iterdir()
    return delivered.rename(delivered.with_name("-Købt & 'betalt'.pdf"))


def test_a_pdf_of_the_whole_paper(scanned: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shop = tmp_path / "for the shop"
    options = ["--set", "processing.languages=eng", "original", "--output", str(shop)]
    assert cli.main([*options, "--", str(scanned)]) == 0
    made = shop / scanned.name
    assert capsys.readouterr().out == f"{made}\n"
    with pikepdf.open(scanned) as usual, pikepdf.open(made) as whole:
        assert str(whole.docinfo["/Title"]) == str(usual.docinfo["/Title"])
        assert "/OCProperties" not in whole.Root, "every program shows it"
        (cleaned,), (paper,) = usual.pages[0].images.values(), whole.pages[0].images.values()
        assert paper.Width > cleaned.Width and paper.Height > cleaned.Height, "nothing is trimmed away"
        assert paper.ColorSpace == "/DeviceRGB"
        shown = np.asarray(pikepdf.PdfImage(paper).as_pil_image())
        assert np.median(shown) < 250, "the paper keeps its tone"
    assert cli.main([*options, str(whole_id(scanned))]) == 0
    assert (shop / f"receipt_{whole_id(scanned)}.pdf").exists()


def whole_id(path: Path) -> str:
    with pikepdf.open(path) as document:
        return str(document.docinfo["/Title"])


def test_one_that_fails_does_not_stop_the_others(
    scanned: Path, base: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    shop = tmp_path / "shop"
    options = ["--set", "processing.languages=eng", "original", "--output"]
    assert cli.main([*options, str(shop), "20000101_000000", str(shop / "none.pdf"), str(scanned)]) == 1
    assert "there is no scan 20000101_000000" in caplog.text and "none.pdf" in caplog.text
    assert [path.name for path in shop.iterdir()] == [scanned.name]
    assert cli.main([*options, str(base / "output"), str(scanned)]) == 2, "it would be taken for another receipt"


def test_without_an_archive(configure: Configure, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="archive"):
        originals.check_folders(tmp_path, configure(folders__archive='""'))
