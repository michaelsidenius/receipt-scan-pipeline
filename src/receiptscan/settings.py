"""Every value that can be changed: where it is described, where it comes from, how it is checked.

Values are fields of small frozen dataclasses, one per section of the configuration file::

    @dataclass(frozen=True)
    class Settings:
        margin_mm: float = option(1.7, "White space around the finished page.", minimum=0)

The same description is used by ``receiptscan config show`` and in docs/configuration.md.

Sources, later ones win: the defaults in the code, the profile of the scanner, the
configuration file, and ``--set section.name=value`` on the command line. A name that does
not exist or a value that does not fit is an error that names the source and the setting.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import sys
import typing
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from . import stages
from .text import readers

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

DEFAULT_FILE = Path("/etc/receiptscan/config.toml")
FILE_VARIABLE = "RECEIPTSCAN_CONFIG"
"""Environment variable that names another configuration file."""


class ConfigError(ValueError):
    """The configuration has a mistake; the message says where."""


def option(
    default: Any, doc: str, *, minimum: float | None = None, maximum: float | None = None, choices: Iterable[str] = ()
) -> Any:
    """A setting: its default, what it means, and what is allowed."""
    metadata = {"doc": doc, "minimum": minimum, "maximum": maximum, "choices": tuple(choices)}
    if isinstance(default, (list, tuple)):
        return field(default=tuple(default), metadata=metadata)
    return field(default=default, metadata=metadata)


@dataclass(frozen=True)
class Folders:
    """Where files are kept. Every folder must exist and be writable for the user who scans."""

    work: Path = option(Path("/var/spool/receiptscan"), "Scans that are being processed or could not be.")
    output: Path = option(Path("/srv/scans"), "Finished PDF files.")
    archive: Path = option(Path(), 'Untouched scans, to process them again later. "" = do not keep them.')
    events: Path = option(Path("/var/lib/receiptscan"), "Notes for the desktop part, and the request for a fine scan.")


@dataclass(frozen=True)
class Capture:
    """Reading the paper with a scan program."""

    command: tuple[str, ...] = option(
        (
            "scanimage",
            "--device-name={device}",
            "--resolution={dpi}",
            "--format=pnm",
            "--batch=page_%03d.pnm",
        ),
        "Program and arguments. It must write page_001, page_002, ... into the folder it is started in. "
        "{device}, {dpi} and {length_mm} are replaced.",
    )
    device: str = option("", "Name of the scanner. The environment variable SCANBD_DEVICE wins over it.")
    dpi: int = option(300, "Resolution of a normal scan.", minimum=75, maximum=1200)
    fine_dpi: int = option(600, "Resolution of a fine scan (receiptscan fine).", minimum=75, maximum=1200)
    fine_minutes: int = option(15, "A request for a fine scan is forgotten after this time.", minimum=1)
    length_mm: float = option(355.5, "Longest page to read.", minimum=10)
    duplex: bool = option(True, "Both sides are read: two images belong to one sheet.")
    attempts: int = option(15, "How often to start the program while it answers with a code in retry_codes.", minimum=1)
    retry_codes: tuple[int, ...] = option((4,), "Exit codes that mean: try again. scanimage: 4 = invalid argument.")
    retry_pause: float = option(0.2, "Seconds between the attempts.", minimum=0)
    jam_codes: tuple[int, ...] = option((6,), "Exit codes that mean: paper jam. scanimage: 6.")
    cover_codes: tuple[int, ...] = option((8,), "Exit codes that mean: the cover is open. scanimage: 8.")
    cancel_codes: tuple[int, ...] = option(
        (8,), "Exit codes that cancel a scan although there are pages: opening the cover stops it. [] = use what came."
    )
    empty_codes: tuple[int, ...] = option(
        (0, 7), "Exit codes that mean: no paper, if there is no page. scanimage: 7. Other codes count as a refusal."
    )
    timeout: float = option(600, "Seconds after which a scan is stopped.", minimum=1)
    too_long_percent: float = option(
        92, "After a jam, print that reaches this far down the page means: the paper was too long.", minimum=1, maximum=100
    )


@dataclass(frozen=True)
class Archive:
    """The untouched scans (folders.archive)."""

    format: str = option(
        "jpeg", "jpeg = small, hardly any loss. png = no loss, about four times as big.", choices=("jpeg", "png")
    )
    jpeg_quality: int = option(95, "For jpeg. Colours are kept at full resolution.", minimum=50, maximum=100)


@dataclass(frozen=True)
class Processing:
    """What happens to the images."""

    stages: tuple[str, ...] = option(
        ("blank", "clarify", "straighten", "trim", "orientation", "order"),
        "The steps, in this order. Each has a section of its own with its settings.",
    )
    dpi: int = option(300, "Scans with a higher resolution are averaged down to this.", minimum=75, maximum=1200)
    languages: str = option("eng", "Languages for the text recognition that decides which way is up, for example dan+eng.")
    attempts: int = option(3, "How often a scan is tried before it is put aside in folders.work/failed.", minimum=1)


@dataclass(frozen=True)
class Pdf:
    """The finished file."""

    jpeg_quality: int = option(90, "Quality of the pages.", minimum=30, maximum=100)
    name: str = option(
        "receipt_{id}",
        "File name without .pdf. {id} is the date and time of the scan. If the text is read (text.readers), {date} is the "
        "date on the receipt and {merchant} the shop, for example {date}-{merchant}. A name that is taken gets _2, _3 ...",
    )
    name_if_unknown: str = option("receipt_{id}", "The name if neither the date nor the shop in pdf.name is known.")
    no_date: str = option("undated", "Stands for {date} if the date is not known or doubtful.")
    no_merchant: str = option("receipt", "Stands for {merchant} if the shop is not known.")
    merchants: tuple[str, ...] = option(
        (),
        'Shops as they shall be called in file names: with "Bakery", BAKERY NORTH and Bakery Ltd. are both Bakery. '
        "The first one that fits is taken; other shops are called what the receipt says.",
    )
    original_layer: bool = option(
        False,
        "Put the page as the scanner saw it into the PDF, too, as a layer that is hidden until somebody turns it on in the "
        "viewer. The file becomes two to three times as big.",
    )
    original_quality: int = option(85, "JPEG quality of the pages in that layer.", minimum=30, maximum=100)
    original_title: str = option("Original scan", "What viewers call the layer.")


@dataclass(frozen=True)
class Text:
    """Making the text of the receipts searchable, and finding shop, date and amounts."""

    readers: tuple[str, ...] = option(
        (),
        "Who reads the pages: ai, tesseract. The first that can do it is used, the next ones are for when it cannot. "
        "An empty list leaves the PDF files without text.",
    )
    save_data: bool = option(True, "Keep text and details as receipt_{id}.text.json in folders.archive.")
    message: bool = option(True, "A message on the desktop if total or date should be looked at.")
    tax_rates: tuple[float, ...] = option(
        (25, 24, 22, 21, 20, 19, 17, 10, 9, 8, 7, 6, 5.5, 5),
        "Tax rates in percent. A tax that comes close to one of them without being right was misread.",
    )
    max_age_years: int = option(15, "A date further back than this was misread.", minimum=1)
    refund_words: tuple[str, ...] = option(
        ("retur", "refund", "return", "gutschrift", "erstattung", "remboursement"),
        "One of these alone on a line, or in front of the total, means money was paid back: the amounts become negative.",
    )
    tip_words: tuple[str, ...] = option(
        ("drikkepenge", "tip", "tips", "trinkgeld", "pourboire", "gratuity", "dricks", "driks"),
        "An amount on a line with one of these is a tip, which is neither among the items nor taxed.",
    )


@dataclass(frozen=True)
class Mend:
    """Looking for harm that the cleaning did to a page, and mending it. Needs a reader (text.readers)."""

    enabled: bool = option(False, "Compare every cleaned page with the untouched one.")
    least_left: float = option(
        0.4, "Print is lost, and put back, where less than this part of it (0-1) is left.", minimum=0, maximum=1
    )
    model: str = option(
        "",
        "Vision model of the service in [ai] that looks at pages that may have got grain. Only those are sent to it. "
        '"" = grain is not looked for.',
    )
    effort: str = option("", 'How much the model thinks first, for example none or low. "" = the service decides.')
    question: Path = option(Path(), 'File with another question for the model. "" = the one of the program.')
    grain_percent: float = option(
        10, "The model is asked if this much of a page became darker beside the text.", minimum=0, maximum=100
    )


@dataclass(frozen=True)
class Desktop:
    """Messages and preview for the person at the scanner (receiptscan desktop)."""

    language: str = option("", 'Language of the messages, for example da. "" = the language of the desktop.')
    viewer: tuple[str, ...] = option(
        ("xdg-open", "{file}"), "Program that shows a finished PDF. An empty list shows nothing."
    )
    player: tuple[str, ...] = option(
        (), 'Program that plays the sounds, for example ["pw-play", "{file}"]. An empty list: no sounds.'
    )
    good_sound: Path = option(Path(), 'Sound file for "scanned, feed the next one". "" = a ping of our own.')
    trouble_sound: Path = option(Path(), 'Sound file for "something needs a look". "" = a low pooong of our own.')


FIXED_SECTIONS: dict[str, type[Any]] = {
    "folders": Folders,
    "capture": Capture,
    "archive": Archive,
    "processing": Processing,
    "pdf": Pdf,
    "text": Text,
    "mend": Mend,
    "desktop": Desktop,
}


def sections() -> dict[str, type[Any]]:
    """All sections: the ones above, one per stage, and one per reader."""
    return {
        **FIXED_SECTIONS,
        **{name: stages.load(name).Settings for name in stages.names()},
        **{name: readers.load(name).Settings for name in readers.names()},
    }


@dataclass(frozen=True)
class Config:
    """The complete configuration."""

    profile: str
    folders: Folders
    capture: Capture
    archive: Archive
    processing: Processing
    pdf: Pdf
    text: Text
    mend: Mend
    desktop: Desktop
    stages: Mapping[str, Any]
    """Settings of every stage, by its name."""
    readers: Mapping[str, Any]
    """Settings of every reader of text, by its name."""


# --- reading -----------------------------------------------------------------


def _convert(value: Any, kind: Any, where: str) -> Any:
    """Checks the type of a value from a file; whole numbers are accepted for fractions."""
    if typing.get_origin(kind) is tuple:
        if not isinstance(value, (list, tuple)):
            raise ConfigError(f"{where}: expected a list, got {value!r}")
        return tuple(_convert(item, typing.get_args(kind)[0], where) for item in value)
    if kind is Path:
        if not isinstance(value, str):
            raise ConfigError(f"{where}: expected a path in quotes, got {value!r}")
        return Path(value).expanduser() if value else Path()
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ConfigError(f"{where}: {value} is not a number that can be used")
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        names = {str: "text in quotes", int: "a whole number", float: "a number", bool: "true or false"}
        raise ConfigError(f"{where}: expected {names[kind]}, got {value!r}")
    return value


def _check(value: Any, metadata: Mapping[str, Any], where: str) -> None:
    if metadata["minimum"] is not None and value < metadata["minimum"]:
        raise ConfigError(f"{where}: {value} is less than {metadata['minimum']}")
    if metadata["maximum"] is not None and value > metadata["maximum"]:
        raise ConfigError(f"{where}: {value} is more than {metadata['maximum']}")
    if metadata["choices"] and value not in metadata["choices"]:
        raise ConfigError(f"{where}: {value!r} is not one of {', '.join(metadata['choices'])}")


def _check_names(chosen: Iterable[str], known: Iterable[str], kind: str, where: str) -> None:
    for name in chosen:
        if name not in known:
            raise ConfigError(f"{where}: there is no {kind} {name!r}; there are: {', '.join(known)}")


def _overlay(values: dict[str, dict[str, Any]], table: Mapping[str, Any], source: str) -> None:
    """Puts the values of one source on top of those collected so far."""
    known = sections()
    for section, content in table.items():
        if section not in known:
            raise ConfigError(f"{source}: there is no section [{section}]")
        if not isinstance(content, Mapping):
            raise ConfigError(f"{source}: [{section}] must be a section")
        fields = {item.name: item for item in dataclasses.fields(known[section])}
        kinds = typing.get_type_hints(known[section])
        for name, value in content.items():
            where = f"{source}: {section}.{name}"
            if name not in fields:
                raise ConfigError(f"{where}: there is no such setting")
            converted = _convert(value, kinds[name], where)
            _check(converted, fields[name].metadata, where)
            if (section, name) == ("processing", "stages"):
                _check_names(converted, stages.names(), "stage", where)
            if (section, name) == ("text", "readers"):
                _check_names(converted, readers.names(), "reader", where)
            values[section][name] = converted


def _parse_assignment(text: str) -> dict[str, dict[str, Any]]:
    """``section.name=value`` from the command line. The value is JSON, or else plain text."""
    name, equals, value = text.partition("=")
    section, dot, key = name.strip().partition(".")
    if not equals or not dot or not section or not key:
        raise ConfigError(f"--set {text}: expected section.name=value")
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        parsed = value
    return {section: {key: parsed}}


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            result: dict[str, Any] = tomllib.load(file)
            return result
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from error


def profiles() -> list[str]:
    """The names of the scanner profiles that come with the program."""
    folder = resources.files("receiptscan") / "profiles"
    return sorted(item.name[: -len(".toml")] for item in folder.iterdir() if item.name.endswith(".toml"))


def _read_profile(name: str, source: str) -> dict[str, Any]:
    if name not in profiles():
        raise ConfigError(f"{source}: there is no profile {name!r}; there are: {', '.join(profiles())}")
    text = (resources.files("receiptscan") / "profiles" / f"{name}.toml").read_text(encoding="utf-8")
    result: dict[str, Any] = tomllib.loads(text)
    return result


def load(file: Path | None = None, assignments: Iterable[str] = (), profile: str | None = None) -> Config:
    """The configuration to use.

    file         configuration file; None = the one in RECEIPTSCAN_CONFIG, or the usual place if it exists
    assignments  ``section.name=value`` texts from the command line
    profile      wins over the profile named in the file, for a scan made with another one
    Raises ConfigError.
    """
    if file is None:
        named = os.environ.get(FILE_VARIABLE)
        file = Path(named) if named else DEFAULT_FILE if DEFAULT_FILE.exists() else None
    table = _read_toml(file) if file else {}
    named_profile = table.pop("profile", "")
    if not isinstance(named_profile, str):
        raise ConfigError(f"{file}: profile must be text in quotes")
    chosen = profile if profile is not None else named_profile

    values: dict[str, dict[str, Any]] = {section: {} for section in sections()}
    if chosen:
        _overlay(values, _read_profile(chosen, str(file) if file else "--profile"), f"profile {chosen}")
    _overlay(values, table, str(file))
    for text in assignments:
        _overlay(values, _parse_assignment(text), "--set")

    made = {section: kind(**values[section]) for section, kind in sections().items()}
    fixed = {section: made.pop(section) for section in FIXED_SECTIONS}
    return Config(
        profile=chosen,
        stages={name: made[name] for name in stages.names()},
        readers={name: made[name] for name in readers.names()},
        **fixed,
    )


# --- showing -----------------------------------------------------------------


def as_toml(value: Any) -> str:
    """One value as it is written in the configuration file."""
    if isinstance(value, Path):
        return json.dumps("" if value == Path() else str(value), ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(as_toml(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def describe(config: Config) -> str:
    """The configuration as a commented TOML file."""
    lines = [f"profile = {as_toml(config.profile)}"]
    for section, kind in sections().items():
        named = {**config.stages, **config.readers}
        settings = named[section] if section in named else getattr(config, section)
        lines += ["", f"# {(kind.__doc__ or '').strip().splitlines()[0]}", f"[{section}]"]
        for item in dataclasses.fields(kind):
            lines.append(f"{item.name} = {as_toml(getattr(settings, item.name))}")
    return "\n".join(lines) + "\n"


KIND_NAMES = {str: "text", int: "whole number", float: "number", bool: "true or false", Path: "path"}


def reference() -> str:
    """docs/configuration.md: every setting, from the same descriptions the program uses."""
    lines = [resources.files("receiptscan").joinpath("reference.md").read_text(encoding="utf-8").rstrip()]
    for section, kind in sections().items():
        lines += ["", f"## [{section}]", "", (kind.__doc__ or "").strip().splitlines()[0], ""]
        if section in stages.names():
            lines += [f"Stage `{section}`: what it does is described in `src/receiptscan/stages/{section}.py`.", ""]
        if section in readers.names():
            lines += [f"Reader `{section}`: how it works is described in `src/receiptscan/text/readers/{section}.py`.", ""]
        lines += ["| Setting | Default | Allowed | Meaning |", "|---|---|---|---|"]
        kinds = typing.get_type_hints(kind)
        for item in dataclasses.fields(kind):
            listed = typing.get_origin(kinds[item.name]) is tuple
            allowed = "list: " + KIND_NAMES[typing.get_args(kinds[item.name])[0]] if listed else KIND_NAMES[kinds[item.name]]
            low, high = item.metadata["minimum"], item.metadata["maximum"]
            if item.metadata["choices"]:
                allowed = ", ".join(item.metadata["choices"])
            elif low is not None and high is not None:
                allowed = f"{low:g} to {high:g}"
            elif low is not None:
                allowed = f"{low:g} or more"
            default = as_toml(item.default).replace("|", "\\|")
            lines.append(f"| `{item.name}` | `{default}` | {allowed} | {item.metadata['doc']} |")
    return "\n".join(lines) + "\n"
