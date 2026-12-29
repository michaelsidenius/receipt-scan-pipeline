"""The receipt as the scanner saw it, for people who want to see the paper itself and not the cleaned page.

There are two ways to it:

* *A layer in the PDF* (``pdf.original_layer``): the untouched page lies exactly over the cleaned one, hidden until somebody
  turns it on in the viewer. Programs that cannot turn layers on show the cleaned page.
* *A PDF of its own* (``receiptscan original``), made from the archive when it is needed, for example to show a receipt in a
  shop. It has no layers, so every program shows it, and the paper is whole: nothing around the print is trimmed away.

In both, the paper is cut out of the scan, straight and the right way up. Its tones are not changed.
"""

from __future__ import annotations

import dataclasses
import io
from collections.abc import Sequence
from pathlib import Path

import pikepdf

from . import archive, pdf, pipeline
from . import job as jobs
from .delivery import write_complete
from .renaming import scan_of
from .settings import Config, ConfigError, Pdf
from .text.model import Page

IMAGE_NAME = "/Original"
"""What the untouched page is called among the images of a page."""
CUTTING = ("trim",)
"""Stages that take away paper because there is no print on it."""


def add_layer(data: bytes, pages: Sequence[Page], settings: Pdf) -> bytes:
    """The PDF ``data`` with the originals of its pages, given in the same order, as one layer that is hidden at first.

    Raises ValueError if the numbers of pages differ.
    """
    with pikepdf.open(io.BytesIO(data)) as document:
        if len(document.pages) != len(pages):
            raise ValueError(f"originals of {len(pages)} pages, but the PDF has {len(document.pages)}")
        # The names are those of the PDF standard: "optional content", in groups. Here one group for all pages.
        layer = document.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.OCG, Name=pikepdf.String(settings.original_title))
        )
        document.Root.OCProperties = pikepdf.Dictionary(
            OCGs=[layer], D=pikepdf.Dictionary(Order=[layer], OFF=[layer], ListMode=pikepdf.Name.AllPages)
        )
        for page, content in zip(document.pages, pages):
            if content.original is None:
                continue
            image = pikepdf.Stream(document, pdf.encode_page(content.original, content.dpi, settings.original_quality, True))
            image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
            image.Height, image.Width = content.original.shape[:2]
            image.ColorSpace, image.BitsPerComponent = pikepdf.Name.DeviceRGB, 8
            image.Filter = pikepdf.Name.DCTDecode
            image.OC = layer
            page.add_resource(document.make_indirect(image), pikepdf.Name.XObject, pikepdf.Name(IMAGE_NAME))
            left, bottom, right, top = pdf.media_box(page)
            pdf.write_over(page, f"{right - left} 0 0 {top - bottom} {left} {bottom} cm {IMAGE_NAME} Do".encode("ascii"))
        result = io.BytesIO()
        document.save(result, min_version="1.5")  # the first version that has layers
        return result.getvalue()


def whole_pages(scan: str, config: Config) -> bytes:
    """A PDF of a scan in the archive with the paper as it is. Raises JobError or OSError.

    It has the same sides as the usual PDF, in the same order; empty backs are left out here, too.
    """
    (job,) = archive.find([scan], config)
    stages = tuple(name for name in config.processing.stages if name not in CUTTING)
    uncut = dataclasses.replace(config, processing=dataclasses.replace(config.processing, stages=stages))
    sheets = pipeline.make_sheets(config.folders.archive, job, uncut)
    images = [(side.original, sheet.dpi) for sheet in sheets for side in sheet.kept()]
    return pdf.make_pdf(images, config.archive.jpeg_quality, job.id, jobs.time_of(job.id), true_colours=True)


def deliver(wanted: str, output: Path, config: Config) -> Path:
    """Writes the PDF of ``whole_pages`` into a folder and returns its path. Nothing there is replaced.

    ``wanted`` is the id of a scan, or the path of a PDF made from one, whatever it is called now; the new file gets the
    same name. Raises JobError, ReadError or OSError.
    """
    path = Path(wanted)
    known = path.suffix.lower() == ".pdf"
    scan = scan_of(path) if known else wanted
    return write_complete(whole_pages(scan, config), output / f"{path.stem if known else f'receipt_{scan}'}.pdf")


def check_folders(output: Path, config: Config) -> None:
    """Raises ConfigError if there is no archive, or if ``output`` is where other programs collect new receipts."""
    if config.folders.archive == Path():
        raise ConfigError("folders.archive is empty: there are no untouched scans")
    if output.resolve() == config.folders.output.resolve():
        raise ConfigError("--output must not be folders.output: the receipt is there already")
