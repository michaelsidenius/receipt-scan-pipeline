"""Texts for the desktop, one file per language. To add a language, add its file."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from importlib import resources

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

DEFAULT = "en"


def languages() -> list[str]:
    """The languages there are."""
    return sorted(item.name[:-5] for item in resources.files(__name__).iterdir() if item.name.endswith(".toml"))


def choose_language(wanted: str = "") -> str:
    """The language to use: the wanted one, or that of the desktop, or English."""
    candidates = [wanted]
    if not wanted:
        candidates += os.environ.get("LANGUAGE", "").split(":")
        candidates += [os.environ.get(name, "") for name in ("LC_ALL", "LC_MESSAGES", "LANG")]
    for candidate in candidates:
        code = candidate.replace("-", "_").split(".")[0].split("_")[0].lower()
        if code in languages():
            return code
    return DEFAULT


def text(language: str, kind: str, time: str, about: Sequence[str] = ()) -> tuple[str, str]:
    """Title and text of a message. Raises KeyError for an unknown kind.

    ``about`` are names of details; those that have a name in the language are put in.
    """
    table = tomllib.loads((resources.files(__name__) / f"{language}.toml").read_text(encoding="utf-8"))
    entry, names = table[kind], table["details"]
    details = names["and"].join(names[name] for name in about if name in names)
    title, body = (entry[part].replace("{time}", time).replace("{details}", details) for part in ("title", "text"))
    return title, body
