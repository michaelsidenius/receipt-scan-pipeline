#!/usr/bin/env python3
"""Compares two folders of PDF files made from the same scans, by what can be read in them.

Usage: compare_results.py [--languages dan+eng] <folder before> <folder after> [another ...]

For every PDF that is in all folders: the number of pages, clear words, amounts and digits that
tesseract reads, and how many of the clear words of the first folder are found again. Files
that got clearly worse are listed first. Needs pdfimages (poppler-utils) and tesseract.
Text recognition of faded print varies by chance: look at the pages before you conclude.
"""

from __future__ import annotations

import argparse
import collections
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from receiptscan.model import Word
from receiptscan.ocr import read_words
from receiptscan.stages.order import amounts, digits
from receiptscan.stages.orientation import clear_words

Result = tuple[int, list[Word]]


def read(pdf: Path, languages: str) -> Result:
    """Number of pages, and the words on all of them."""
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["pdfimages", "-png", "--", str(pdf), f"{folder}/p"], check=True)
        pages = sorted(Path(folder).glob("p-*.png"))
        words: list[Word] = []
        for page in pages:
            words += read_words(np.asarray(Image.open(page).convert("RGB")), languages, 300)
        return len(pages), words


def text_of(words: list[Word]) -> collections.Counter[str]:
    return collections.Counter(w.text for w in words if clear_words([w], 80))


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--languages", default="eng")
    parser.add_argument("folders", nargs="+", type=Path)
    options = parser.parse_args()
    names = sorted(set.intersection(*({p.name for p in folder.glob("*.pdf")} for folder in options.folders)))
    if len(options.folders) < 2 or not names:
        parser.error("give two folders with files of the same names")

    tasks = [(folder, name) for name in names for folder in options.folders]
    with ThreadPoolExecutor(14) as pool:
        results = dict(zip(tasks, pool.map(lambda task: read(task[0] / task[1], options.languages), tasks)))

    rows, totals = [], collections.defaultdict(lambda: np.zeros(5))
    for name in names:
        first = text_of(results[options.folders[0], name][1])
        line, worst = [], 0.0
        for folder in options.folders:
            pages, words = results[folder, name]
            again = sum((first & text_of(words)).values()) / max(1, sum(first.values()))
            values = pages, clear_words(words, 60), amounts(words), digits(words), 100 * again
            totals[folder] += values
            line.append("{:2d}p {:4d}w {:3d}a {:4d}d {:4.0f}%".format(*map(round, values[:4]), values[4]))
            worst = max(worst, 1 - again, 0.5 if pages != results[options.folders[0], name][0] else 0)
        rows.append((worst, f"{name:32s} " + "  | ".join(line)))
    print("p = pages, w = clear words, a = amounts, d = digits, % = clear words of the first folder found again")
    for _, row in sorted(rows, reverse=True):
        print(row)
    for folder in options.folders:
        t = totals[folder]
        print(
            f"{folder}: {t[0]:.0f} pages, {t[1]:.0f} words, {t[2]:.0f} amounts, {t[3]:.0f} digits, {t[4] / len(names):.1f} %"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
