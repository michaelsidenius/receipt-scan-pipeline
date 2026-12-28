"""Names for the finished files, for example 2026-12-24-Bakery.pdf.

The template is ``pdf.name``. What a model read on a receipt is data from outside: whatever it says, it becomes one plain
file name in the folder of the results, never a path.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from .settings import Pdf
from .text.model import Reading

LONGEST = 120
"""Bytes of the name of a shop. A file name has room for 255, also for the date and what else is added."""
SHOUTED = 5
"""From this many capitals on, a word is written in small letters: BAKERY, but not IKEA."""


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def _known(merchant: str, names: Iterable[str]) -> str | None:
    """The first of the names whose words stand in this order in the name on the receipt."""
    printed = _words(merchant)
    for name in names:
        wanted = _words(name)
        if wanted and any(printed[start : start + len(wanted)] == wanted for start in range(len(printed))):
            return name
    return None


def _calmer(name: str) -> str:
    """HOLT BAKERY becomes Holt Bakery. Names with small letters, and short ones like IKEA, stay as they are."""
    if not name.isupper() or not any(len(word) >= SHOUTED for word in _words(name)):
        return name
    return re.sub(r"[^\W\d_]+", lambda word: word[0].capitalize(), name)


def _safe(name: str) -> str:
    """Without characters that are not allowed in file names, on this system or on others."""
    name = re.sub(r"\b(\w)/(\w)\b", r"\1\2", name)  # A/S, S/A
    name = "".join(character if character.isprintable() else " " for character in name)
    name = re.sub(r"\s*[/\\|]\s*", " - ", name)
    name = re.sub(r"\s+", " ", re.sub(r'[<>:"?*]', " ", name))
    name = name.encode("utf-8", "ignore")[:LONGEST].decode("utf-8", "ignore")
    # No hidden files, nothing that looks like an option, and no dot or space at the end.
    return name.strip(" .-_,")


def shop(merchant: str | None, known: Sequence[str] = ()) -> str | None:
    """The name of a shop as part of a file name. None if there is none that can be used."""
    if not merchant:
        return None
    return _safe(_known(merchant, known) or _calmer(merchant)) or None


def printed_name(reading: Reading, known: Sequence[str]) -> str | None:
    """The known shop whose name stands alone on a line. Card slips often have it only at the end, where models miss it."""
    lines = [_words(" ".join(span.text for span in line)) for page in reading.pages for line in page.lines()]
    return next((name for name in known if _words(name) in lines), None)


def file_name(settings: Pdf, scan: str, reading: Reading | None = None) -> str:
    """The name, without .pdf, for the scan with this id.

    A date that is doubtful is worse than none, because nobody would look for the receipt under another one.
    """
    details = reading.details if reading else None
    doubtful = {doubt.detail for doubt in reading.doubts} if reading else set()
    date = details.date.isoformat() if details and details.date and "date" not in doubtful else None
    merchant = shop(details.merchant, settings.merchants) if details else None
    if reading and not merchant:
        merchant = shop(printed_name(reading, settings.merchants))
    known = {"date": date, "merchant": merchant}
    asked = [name for name in known if f"{{{name}}}" in settings.name]
    template = settings.name if not asked or any(known[name] for name in asked) else settings.name_if_unknown
    parts = {"id": scan, "date": date or settings.no_date, "merchant": merchant or settings.no_merchant}
    # In one go, so that nothing in the name of a shop is taken for a part of the template.
    return re.sub(r"\{(id|date|merchant)\}", lambda match: parts[match[1]], template)
