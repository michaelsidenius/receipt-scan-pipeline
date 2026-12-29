"""The command line: receiptscan <command>."""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import multiprocessing
import os
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

from . import __version__, archive, desktop, doctor, events, files, originals, renaming, settings, workflow
from . import job as jobs
from .delivery import write_complete
from .job import Job
from .text.model import ReadError, Reading

log = logging.getLogger("receiptscan")


def build_parser() -> argparse.ArgumentParser:
    """All commands and their options."""
    parser = argparse.ArgumentParser(prog="receiptscan", description="Turns scanned receipts into clean PDF files.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, metavar="FILE", help=f"configuration file (default: {settings.DEFAULT_FILE})")
    parser.add_argument(
        "--set", action="append", default=[], metavar="SECTION.NAME=VALUE", help="change one setting; can be repeated"
    )
    parser.add_argument("--profile", help="scanner profile, instead of the one in the configuration")
    parser.add_argument("--syslog", action="store_true", help="write messages to the system log, not to the terminal")
    parser.add_argument("--verbose", action="store_true", help="more messages")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    scan = commands.add_parser("scan", help="read the paper, then process it")
    scan.add_argument(
        "--wait", action="store_true", help="wait until the PDF is ready, instead of working in the background"
    )
    commands.add_parser("process", help="process scans that are still waiting")
    commands.add_parser("fine", help="make the next scan a fine one, for faded receipts")
    commands.add_parser("desktop", help="show finished scans and messages (started by the desktop session)")
    commands.add_parser("doctor", help="check whether everything needed is there")

    again = commands.add_parser("reprocess", help="process scans from the archive again")
    again.add_argument("--output", type=Path, required=True, metavar="FOLDER", help="folder for the PDF files")
    again.add_argument("--jobs", type=int, default=4, metavar="N", help="scans at the same time (default: 4)")
    again.add_argument(
        "--dpi", type=int, default=archive.USUAL_DPI, help="for scans without a description (default: %(default)s)"
    )
    again.add_argument("scans", nargs="*", metavar="ID", help="for example 20261224_183000; default: all")

    original = commands.add_parser("original", help="make a PDF of the untouched paper, for example to show it in a shop")
    original.add_argument("--output", type=Path, required=True, metavar="FOLDER", help="folder for the PDF files")
    original.add_argument(
        "receipts", nargs="+", metavar="RECEIPT", help="a finished PDF, whatever its name is now, or the id of a scan"
    )

    read = commands.add_parser("read", help="read the text of receipts that are files: photos, scans, PDF files of images")
    read.add_argument("files", nargs="+", type=Path, metavar="FILE", help="each file is one receipt, the right way up")
    read.add_argument(
        "--output",
        type=Path,
        metavar="FOLDER",
        help="write searchable PDF files and the data as JSON there, instead of showing the data",
    )
    read.add_argument("--jobs", type=int, default=4, metavar="N", help="files at the same time (default: 4)")

    rename = commands.add_parser("rename", help="give PDF files of earlier scans the names that pdf.name asks for")
    rename.add_argument("files", nargs="+", type=Path, metavar="FILE", help="they stay in their folder")
    rename.add_argument("--dry-run", action="store_true", help="only show the new names")

    config = commands.add_parser("config", help="look at the configuration")
    config.add_argument(
        "what",
        choices=("show", "check", "profiles", "reference"),
        help="show = all settings in use; check = look for mistakes; profiles = the scanners it knows; "
        "reference = the text of docs/configuration.md",
    )
    return parser


def set_up_log(syslog: bool, verbose: bool) -> None:
    """Messages to the terminal or to the system log (journalctl -t receiptscan)."""
    handler: logging.Handler = logging.StreamHandler()
    formatter = logging.Formatter("%(message)s")
    if syslog:
        try:
            handler = logging.handlers.SysLogHandler("/dev/log")
            formatter = logging.Formatter("receiptscan[%(process)d]: %(message)s")
        except OSError:
            pass
    handler.setFormatter(formatter)
    log.addHandler(handler)
    log.setLevel(logging.DEBUG if verbose else logging.INFO)


# --- commands ----------------------------------------------------------------


def _scan(config: settings.Config, wait: bool) -> int:
    folder = workflow.scan(config)
    if folder is None:
        return 1
    if wait:
        return 0 if workflow.process_pending(config, first=folder) else 1
    if workflow.in_background():
        workflow.process_pending(config, first=folder)
        logging.shutdown()
        sys.exit(0)
    return 0


def _reprocess_one(task: tuple[Job, argparse.Namespace]) -> str:
    """In a process of its own. Returns a line about the result."""
    job, options = task
    config = settings.load(options.config, options.set, options.profile or job.profile or None)
    try:
        pages = workflow.make_pages(config.folders.archive, job, config)
        data, reading = workflow.add_text(workflow.make_pdf(pages, job, config), pages, job, config)
        if reading and config.text.save_data:
            workflow.save_reading(reading, job, options.output)
        # Named after the scan, so that the results of two versions can be compared.
        return f"{job.id}: {write_complete(data, options.output / f'receipt_{job.id}.pdf', replace=True)}"
    except Exception as error:  # one scan that fails must not stop the others
        return f"{job.id}: FAILED: {type(error).__name__}: {error}"


def _reprocess(config: settings.Config, options: argparse.Namespace) -> int:
    if config.folders.archive == Path():
        raise settings.ConfigError("folders.archive is empty: there are no scans to process again")
    options.output.mkdir(parents=True, exist_ok=True)
    if options.output.resolve() == config.folders.output.resolve():
        raise settings.ConfigError("--output must not be folders.output: compare the results first")
    todo = [(job, options) for job in archive.find(options.scans, config, options.dpi)]
    failed = 0
    # Fresh processes: a copy of one that has threads can wait for ever for a lock that nobody holds any more.
    with ProcessPoolExecutor(max(1, options.jobs), mp_context=multiprocessing.get_context("spawn")) as pool:
        for line in pool.map(_reprocess_one, todo):
            print(line)
            failed += "FAILED" in line
    return 1 if failed else 0


def _original(config: settings.Config, options: argparse.Namespace) -> int:
    originals.check_folders(options.output, config)
    if not options.verbose:
        log.setLevel(logging.WARNING)  # What the stages found is of no interest here.
    options.output.mkdir(parents=True, exist_ok=True)
    failed = False
    for receipt in options.receipts:
        try:
            print(originals.deliver(receipt, options.output, config))
        except (jobs.JobError, ReadError, OSError) as error:
            log.error("%s", error)
            failed = True
    return 1 if failed else 0


def _read(config: settings.Config, options: argparse.Namespace) -> int:
    if not config.text.readers:
        raise settings.ConfigError('text.readers is empty: choose who reads, for example --set text.readers=["tesseract"]')
    if options.output:
        options.output.mkdir(parents=True, exist_ok=True)
    failed = False
    shown = {}

    def read(path: Path) -> tuple[bytes, Reading] | str:
        try:
            return files.read(path, config)
        except (ReadError, OSError) as error:
            return str(error)

    with ThreadPoolExecutor(max(1, options.jobs)) as pool:
        for path, result in zip(options.files, pool.map(read, options.files)):
            if isinstance(result, str):
                log.error("%s", result)
                failed = True
                continue
            data, reading = result
            if options.output:
                # The PDF may be read from the same folder, so nothing is ever replaced.
                target = write_complete(data, options.output / f"{path.stem}.pdf")
                text = json.dumps(reading.as_data(), ensure_ascii=False, indent=1) + "\n"
                write_complete(text.encode(), target.with_suffix(".text.json"), replace=True)
                print(target)
            else:
                shown[str(path)] = reading.as_data()
    if shown:
        print(json.dumps(shown, ensure_ascii=False, indent=1))
    return 1 if failed else 0


def _rename(config: settings.Config, options: argparse.Namespace) -> int:
    failed = False
    for path in options.files:
        try:
            new = renaming.rename(path, config, options.dry_run)
        except (ReadError, OSError) as error:
            log.error("%s", error)
            failed = True
            continue
        if new != path:
            print(f"{path.name} -> {new.name}")
    return 1 if failed else 0


def _doctor(config: settings.Config) -> int:
    results = list(doctor.check(config))
    for good, text in results:
        print(("ok       " if good else "PROBLEM  ") + text)
    return 0 if all(good for good, _ in results) else 1


def _config(config: settings.Config, what: str) -> int:
    if what == "show":
        print(settings.describe(config), end="")
    elif what == "check":
        print("no mistakes")
    elif what == "profiles":
        print("\n".join(settings.profiles()))
    else:
        print(settings.reference(), end="")
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    """Runs one command and returns the exit code: 0 = well, 1 = not, 2 = wrong use or configuration."""
    options = build_parser().parse_args(arguments)
    set_up_log(options.syslog, options.verbose)
    # Everybody in the group of the folders may finish or clear up what the button started.
    os.umask(0o002)
    try:
        config = settings.load(options.config, options.set, options.profile)
        if options.command == "scan":
            return _scan(config, options.wait)
        if options.command == "process":
            return 0 if workflow.process_pending(config) else 1
        if options.command == "fine":
            events.request_fine(config.folders.events)
            return 0
        if options.command == "desktop":
            desktop.run(config)
            return 0
        if options.command == "read":
            return _read(config, options)
        if options.command == "original":
            return _original(config, options)
        if options.command == "rename":
            return _rename(config, options)
        if options.command == "doctor":
            return _doctor(config)
        if options.command == "reprocess":
            return _reprocess(config, options)
        return _config(config, options.what)
    except settings.ConfigError as error:
        log.error("configuration: %s", error)
        return 2
    except (OSError, jobs.JobError) as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
