"""Puts invisible text over the pages of a PDF, so that it can be searched and copied.

The images stay as they are. The text is written with a font without shapes, made for this purpose by the
tesseract project (glyphless.ttf, Apache License 2.0): every character has the same width, so a piece of text is
stretched to the place where it stands on the paper.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from importlib import resources
from typing import Any

import pikepdf

from .model import PageText, Span

FONT_NAME = "/ReceiptText"
ADVANCE = 0.5
"""Width of every character, as a part of the font size."""
LAST_CHARACTER = 0xFFFF
"""The last one that has a single code in UTF-16."""

UNICODE_MAP = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<0000> <FFFF>
endcodespacerange
1 beginbfrange
<0000> <FFFF> <0000>
endbfrange
endcmap
CMapName currentdict /CMap defineresource pop
end
end
"""
"""Says that the codes in the page are Unicode."""


def media_box(page: pikepdf.Page) -> tuple[float, float, float, float]:
    """Left, bottom, right and top of a page in points."""
    values: Any = page.mediabox
    left, bottom, right, top = (float(value) for value in values)
    return left, bottom, right, top


def _font(pdf: pikepdf.Pdf) -> pikepdf.Object:
    data = (resources.files("receiptscan.text") / "glyphless.ttf").read_bytes()
    descriptor = pikepdf.Dictionary(
        Type=pikepdf.Name.FontDescriptor,
        FontName=pikepdf.Name.GlyphLessFont,
        FontFile2=pdf.make_indirect(pikepdf.Stream(pdf, data, Length1=len(data))),
        FontBBox=[0, 0, round(ADVANCE * 1000), 1000],
        Flags=5,
        ItalicAngle=0,
        Ascent=1000,
        Descent=-1,
        CapHeight=1000,
        StemV=80,
    )
    descendant = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.CIDFontType2,
        BaseFont=pikepdf.Name.GlyphLessFont,
        CIDSystemInfo=pikepdf.Dictionary(Registry=b"Adobe", Ordering=b"Identity", Supplement=0),
        FontDescriptor=pdf.make_indirect(descriptor),
        DW=round(ADVANCE * 1000),
        # Every character shows glyph 1, the empty one.
        CIDToGIDMap=pdf.make_indirect(pikepdf.Stream(pdf, b"\x00\x01" * 65536)),
    )
    return pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type0,
            BaseFont=pikepdf.Name.GlyphLessFont,
            Encoding=pikepdf.Name("/Identity-H"),
            DescendantFonts=[pdf.make_indirect(descendant)],
            ToUnicode=pdf.make_indirect(pikepdf.Stream(pdf, UNICODE_MAP)),
        )
    )


def _place(span: Span, last_in_line: bool, page: tuple[float, float, float, float]) -> str:
    """The commands that write one span. ``page`` is left, bottom, width and height in points."""
    left, bottom, width, height = page
    x0, y0, x1, y1 = span.box
    size = max(1.0, (y1 - y0) * height)
    # A space between the columns of a line, so that copied text does not run together.
    # Every code is one character for the font; the few that need two codes are not found on receipts.
    text = "".join(character if ord(character) <= LAST_CHARACTER else "?" for character in span.text)
    codes = (text if last_in_line else text + " ").encode("utf-16-be", "replace")
    stretch = 100 * (x1 - x0) * width / (len(text) * ADVANCE * size)
    x, y = left + x0 * width, bottom + (1 - y1) * height
    return f"{FONT_NAME} {size:.2f} Tf {stretch:.2f} Tz 1 0 0 1 {x:.2f} {y:.2f} Tm <{codes.hex()}> Tj"


def add_text(data: bytes, pages: Sequence[PageText]) -> bytes:
    """The PDF ``data`` with the text of its pages, given in the same order.

    Raises ValueError if the numbers of pages differ. The same input always gives the same file.
    """
    with pikepdf.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) != len(pages):
            raise ValueError(f"text for {len(pages)} pages, but the PDF has {len(pdf.pages)}")
        font = _font(pdf)
        for page, text in zip(pdf.pages, pages):
            left, bottom, right, top = media_box(page)
            place = left, bottom, right - left, top - bottom
            commands = [_place(span, span is line[-1], place) for line in text.lines() for span in line]
            if not commands:
                continue
            page.add_resource(font, pikepdf.Name.Font, pikepdf.Name(FONT_NAME))
            # 3 Tr = invisible. The old content is wrapped, so that nothing it changed is left.
            content = "\n".join(["q BT 3 Tr", *commands, "ET Q"])
            page.contents_add(b"q\n", prepend=True)
            page.contents_add(b"\nQ\n" + content.encode("ascii"))
        result = io.BytesIO()
        pdf.save(result, deterministic_id=True)
        return result.getvalue()
