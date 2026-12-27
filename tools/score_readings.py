#!/usr/bin/env python3
"""Compares readings of receipts with what really stands on them, to choose between readers, models or questions.

Usage: score_readings.py <truth.json> <folder> [another ...]

The folders are made by ``receiptscan read --output <folder>`` or ``receiptscan reprocess --output <folder>``, each
with other settings. The truth is written by hand, one entry per receipt, by the name of its file without .pdf:

    {"receipt_20261224_183000": {"date": "2026-12-24", "total": "273.45", "vat": "54.69",
                                 "merchant": "bogh", "amounts": ["189.95", "83.50"]}}

Every value can be left out; null means that it is not on the paper. ``merchant`` is a part of the name, in any case.
``amounts`` are numbers that must be found in the text. For each folder the program prints how many values are
right, and which wrong ones nobody would have noticed, because the program had no doubt about them.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from receiptscan.text import values

AMOUNTS = ("total", "vat")


def is_right(name: str, expected: Any, found: Any) -> bool:
    """Whether a detail of the reading is what stands on the paper."""
    if expected is None or found is None:
        return expected is found
    if name in AMOUNTS:
        return Decimal(str(expected)) == Decimal(str(found))
    if name == "merchant":
        return str(expected).casefold() in str(found).casefold()
    return str(expected) == str(found)


def score(folder: Path, truth: dict[str, dict[str, Any]]) -> list[str]:
    """The lines to print about one folder."""
    right: Counter[str] = Counter()
    asked: Counter[str] = Counter()
    seconds, unnoticed, missing = [], [], []
    for receipt, expected in truth.items():
        file = folder / f"{receipt}.text.json"
        if not file.exists():
            missing.append(receipt)
            continue
        reading = json.loads(file.read_text(encoding="utf-8"))
        details = reading.get("details") or {}
        doubtful = {doubt["detail"] for doubt in reading.get("doubts", [])}
        seconds.append(float(reading.get("usage", {}).get("seconds", 0)))
        for name in ("date", "time", "total", "vat", "currency", "merchant"):
            if name not in expected:
                continue
            asked[name] += 1
            if is_right(name, expected[name], details.get(name)):
                right[name] += 1
            elif details and name not in doubtful:
                unnoticed.append(f"{receipt}: {name} is {expected[name]}, not {details.get(name)}")
        in_text = values.amounts("\n".join(page["text"] for page in reading["pages"]))
        wanted = [Decimal(amount) for amount in expected.get("amounts", [])]
        asked["amounts in the text"] += len(wanted)
        right["amounts in the text"] += sum(amount in in_text for amount in wanted)
    lines = [f"{folder}: {len(seconds)} receipts, {statistics.median(seconds or [0]):.1f} seconds each"]
    lines += [f"  {name:20} {right[name]:4} of {count}" for name, count in asked.items() if count]
    lines += [f"  wrong without a doubt: {text}" for text in unnoticed]
    lines += [f"  not there: {receipt}" for receipt in missing]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage="%(prog)s <truth.json> <folder> ..."
    )
    parser.add_argument("truth", type=Path)
    parser.add_argument("folders", nargs="+", type=Path)
    options = parser.parse_args()
    truth = json.loads(options.truth.read_text(encoding="utf-8"))
    for folder in options.folders:
        print("\n".join(score(folder, truth)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
