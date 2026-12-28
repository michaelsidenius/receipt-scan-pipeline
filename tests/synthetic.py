"""Draws receipts and scans of them, so that no real receipt is needed for the tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

DPI = 300
WIDTH = 2544
"""Pixels across the scanner."""
BACKGROUND = 190
PAPER = 228
SCATTER_MM = 0.25
OFFSET_ROWS = 57
"""Side 1 lies this much later in the image than side 2 (4.83 mm)."""
FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf",
)

FRONT = [
    "NORDLYS BOGHANDEL",
    "Storegade 12",
    "8000 Aarhus",
    "",
    "Roman hardback   189,95",
    "Kuglepen sort     24,50",
    "Notesbog liniert  59,00",
    "",
    "TOTAL            273,45",
    "Heraf moms        54,69",
    "",
    "Dato 24-12-2026  12:34",
    "Tak for besøget",
]
BACK = ["Byttes inden tredive dage", "Husk kvitteringen", "Velkommen tilbage"]


def font(size: int) -> ImageFont.FreeTypeFont:
    """A font with letters of equal width, as receipts have."""
    for name in FONTS:
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    raise RuntimeError("the tests need the font DejaVu Sans Mono (package fonts-dejavu-core)")


@dataclass
class Receipt:
    """What is on a piece of paper, and how it went through the scanner."""

    front: list[str] = field(default_factory=lambda: list(FRONT))
    back: list[str] = field(default_factory=list)
    ink: int = 30
    """Tone of the print, 0 = black."""
    back_ink: int | None = None
    """Tone of the print on the back, if it is another one."""
    fade: float = 0.0
    """How much of the print of the front has gone at the right edge, 0-1; less to the left, as on old thermal paper."""
    width_mm: float = 80
    length_mm: float = 120
    angle: float = 0
    """How askew it was pulled in, in degrees."""
    shine: float = 0.0
    """How much of the print is seen from the other side."""
    bar: bool = False
    """A solid black bar below the text of the front."""
    logo_back: bool = False
    """Red logos on the back."""
    tint: tuple[int, int, int] | None = None
    """Colour of a field behind the text of the front, printed as fine grain."""
    header: bool = False
    """A grey bar of dots with print on it, as above the table of an invoice."""
    holes: int = 0
    """Punched holes along the left edge of the front, 80 mm apart."""


def pixels(millimetres: float) -> int:
    return round(millimetres / 25.4 * DPI)


def draw(lines: list[str], receipt: Receipt, ink: int | None = None) -> Image.Image:
    """One side of the paper, without the scanner. ``ink``: the tone of the print if it is not that of the receipt."""
    size = pixels(receipt.width_mm), pixels(receipt.length_mm)
    image = Image.new("RGB", size, (PAPER,) * 3)
    pen = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        pen.text((60, 90 + number * 58), line, font=font(38), fill=(receipt.ink if ink is None else ink,) * 3)
    return image


def draw_logos(receipt: Receipt) -> Image.Image:
    """A back with nothing but the logo of the shop."""
    image = draw([], receipt)
    pen = ImageDraw.Draw(image)
    for top in range(100, image.height - 200, 400):
        pen.rectangle((150, top, image.width - 150, top + 160), fill=(205, 30, 40))
        pen.text((230, top + 50), "NORDLYS", font=font(60), fill=(PAPER,) * 3)
    return image


def draw_tint(image: Image.Image, colour: tuple[int, int, int]) -> Image.Image:
    """Lays a field over the paper with a margin around it. A weak colour has the strongest grain, as in print."""
    paper = np.asarray(image).astype(np.float32)
    field_of = paper[40:-40, 40:-40]
    grain = np.random.default_rng(5).normal(0, 1, field_of.shape)
    share = np.array(colour, dtype=np.float32) / PAPER
    field_of *= np.clip(share + grain * (1 - share) * 0.25, 0, 1)
    return Image.fromarray(paper.astype(np.uint8))


def draw_header(image: Image.Image, text: str) -> None:
    """A bar of dots across the paper, 5 mm high, near the lower end."""
    top, height = image.height - 200, 60
    rows, columns = np.mgrid[0:height, 0 : image.width - 120]
    dots = np.where((rows // 2 + columns // 2) % 2, 60, 170).astype(np.uint8)
    image.paste(Image.fromarray(np.stack([dots] * 3, 2)), (60, top))
    ImageDraw.Draw(image).text((90, top + 8), text, font=font(38), fill=(20,) * 3)


def hole_places(receipt: Receipt) -> list[tuple[int, int]]:
    """The middle of each hole on the front, in pixels."""
    first = (receipt.length_mm - 80 * (receipt.holes - 1)) / 2
    return [(pixels(12), pixels(first + 80 * number)) for number in range(receipt.holes)]


def _punch(paper: Image.Image, receipt: Receipt, mirrored: bool) -> Image.Image:
    """Cuts the holes: the background is seen, and a shadow at their upper edge."""
    radius = pixels(2.75)
    paper = paper.convert("RGBA")
    pen = ImageDraw.Draw(paper)
    for column, row in hole_places(receipt):
        middle = paper.width - 1 - column if mirrored else column
        circle = (middle - radius, row - radius, middle + radius, row + radius)
        pen.ellipse(circle, fill=(BACKGROUND, BACKGROUND, BACKGROUND, 255))
        pen.arc(circle, 180, 360, fill=(70, 70, 70, 255), width=pixels(0.7))
    return paper


def _on_scanner(paper: Image.Image, receipt: Receipt, mirrored: bool, rows: int, offset: int) -> np.ndarray:
    angle = -receipt.angle if mirrored else receipt.angle
    paper = _punch(paper, receipt, mirrored).rotate(angle, expand=True, resample=Image.BICUBIC)
    page = Image.new("RGBA", (WIDTH, rows), (BACKGROUND, BACKGROUND, BACKGROUND, 255))
    page.alpha_composite(paper, ((WIDTH - paper.width) // 2, 80 + offset))
    noise = np.random.default_rng(7).normal(0, 1.2, (rows, WIDTH, 1))
    return np.clip(np.asarray(page.convert("RGB")) + noise, 0, 255).astype(np.uint8)


def _seen_through(other: np.ndarray, receipt: Receipt) -> np.ndarray:
    """What the print of the other side does to this one. The paper scatters the light, so it is blurred."""
    blur = pixels(SCATTER_MM)
    return 1 - receipt.shine * (1 - ndimage.gaussian_filter(other[:, ::-1], (blur, blur, 0)) / PAPER)


def scan(receipt: Receipt, filling: int = 200) -> list[np.ndarray]:
    """Both sides as the scanner delivers them, with ``filling`` even rows at the end."""
    front_image = draw(receipt.front, receipt)
    if receipt.bar:
        ImageDraw.Draw(front_image).rectangle((60, 1000, 800, 1150), fill=(receipt.ink,) * 3)
    if receipt.header:
        draw_header(front_image, "Antal   Pris   Sum")
    if receipt.tint:
        front_image = draw_tint(front_image, receipt.tint)
    front = np.asarray(front_image).astype(np.float32)
    left = 1 - receipt.fade * np.linspace(0, 1, front.shape[1], dtype=np.float32)[None, :, None]
    front = PAPER - (PAPER - front) * left
    back_image = draw_logos(receipt) if receipt.logo_back else draw(receipt.back, receipt, receipt.back_ink)
    back = np.asarray(back_image).astype(np.float32)
    if receipt.shine:
        front, back = front * _seen_through(back, receipt), back * _seen_through(front, receipt)
    lean = abs(np.sin(np.radians(receipt.angle))) * pixels(receipt.width_mm)
    rows = pixels(receipt.length_mm) + round(lean) + 80 + OFFSET_ROWS + 120
    pages = [
        _on_scanner(Image.fromarray(front.astype(np.uint8)), receipt, False, rows, OFFSET_ROWS),
        _on_scanner(Image.fromarray(back.astype(np.uint8)), receipt, True, rows, 0),
    ]
    return [np.pad(page, ((0, filling), (0, 0), (0, 0)), constant_values=238) for page in pages]


def stop_early(pages: list[np.ndarray], millimetres: float) -> list[np.ndarray]:
    """The scan as if the scanner had stopped at this height; the rest is filling."""
    rows = pixels(millimetres)
    return [np.pad(page[:rows], ((0, len(page) - rows), (0, 0), (0, 0)), constant_values=238) for page in pages]


def save(pages: list[np.ndarray], folder: Path) -> tuple[str, ...]:
    """Writes the pages as the scan program would, and returns their names."""
    names = []
    for number, page in enumerate(pages, start=1):
        names.append(f"page_{number:03d}.pnm")
        Image.fromarray(page).save(folder / names[-1], "PPM")
    return tuple(names)
