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


def pixels(millimetres: float) -> int:
    return round(millimetres / 25.4 * DPI)


def draw(lines: list[str], receipt: Receipt) -> Image.Image:
    """One side of the paper, without the scanner."""
    size = pixels(receipt.width_mm), pixels(receipt.length_mm)
    image = Image.new("RGB", size, (PAPER,) * 3)
    pen = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        pen.text((60, 90 + number * 58), line, font=font(38), fill=(receipt.ink,) * 3)
    return image


def draw_logos(receipt: Receipt) -> Image.Image:
    """A back with nothing but the logo of the shop."""
    image = draw([], receipt)
    pen = ImageDraw.Draw(image)
    for top in range(100, image.height - 200, 400):
        pen.rectangle((150, top, image.width - 150, top + 160), fill=(205, 30, 40))
        pen.text((230, top + 50), "NORDLYS", font=font(60), fill=(PAPER,) * 3)
    return image


def _on_scanner(paper: Image.Image, receipt: Receipt, mirrored: bool, rows: int, offset: int) -> np.ndarray:
    angle = -receipt.angle if mirrored else receipt.angle
    paper = paper.convert("RGBA").rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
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
    front = np.asarray(front_image).astype(np.float32)
    back_image = draw_logos(receipt) if receipt.logo_back else draw(receipt.back, receipt)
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


def save(pages: list[np.ndarray], folder: Path) -> tuple[str, ...]:
    """Writes the pages as the scan program would, and returns their names."""
    names = []
    for number, page in enumerate(pages, start=1):
        names.append(f"page_{number:03d}.pnm")
        Image.fromarray(page).save(folder / names[-1], "PPM")
    return tuple(names)
