"""Draws docs/example.png: a scan of an invented receipt next to the page made from it.

Usage: PYTHONPATH=src:tests python3 tools/draw_example.py docs/example.png
"""

import sys
from pathlib import Path

import synthetic
from PIL import Image

from receiptscan import pipeline, settings

HEIGHT = 700

config = settings.load(Path("/dev/null"), ["processing.languages=eng"], "canon-p208ii")
receipt = synthetic.Receipt(angle=9, ink=125, shine=0.25, back=[*synthetic.BACK, "", "Ombytning kun med bon"], length_mm=110)
pages = [pipeline.without_filling(page) for page in synthetic.scan(receipt)]
sheet = pipeline.Sheet(1, [pipeline.Side(f"side {number}", page) for number, page in enumerate(pages, 1)], synthetic.DPI)
pipeline.process(sheet, config)

middle = synthetic.WIDTH // 2
pictures = [Image.fromarray(pages[0][:, middle - 750 : middle + 750]), Image.fromarray(sheet.kept()[0].image)]
pictures = [picture.resize((round(picture.width * HEIGHT / picture.height), HEIGHT)) for picture in pictures]
canvas = Image.new("RGB", (sum(picture.width for picture in pictures) + 90, HEIGHT + 60), (90, 100, 115))
left = 30
for picture in pictures:
    canvas.paste(picture, (left, 30))
    left += picture.width + 30
canvas.quantize(64).save(sys.argv[1], optimize=True)
