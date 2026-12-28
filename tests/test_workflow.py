"""From the paper to the PDF, with a scanner of paper and glue."""

from __future__ import annotations

import datetime
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import synthetic
from conftest import FakeScanner
from receiptscan import cli, events, job, ocr, workflow
from receiptscan.settings import Config
from synthetic import Receipt

Configure = Callable[..., Config]
SOURCE = Path(workflow.__file__).parent.parent


def pictures(pdf: Path) -> list[Image.Image]:
    """The pages of a finished PDF: every one is one JPEG image."""
    data = pdf.read_bytes()
    found = re.findall(rb"stream\r?\n(\xff\xd8\xff.*?)\r?\nendstream", data, re.DOTALL)
    return [Image.open(io.BytesIO(item)).convert("RGB") for item in found]


def text(pdf: Path) -> str:
    return " ".join(word.text for page in pictures(pdf) for word in ocr.read_words(np.asarray(page), "eng", synthetic.DPI))


def kinds(config: Config) -> list[str]:
    return [event.kind for event in events.take(config.folders.events)]


def finished(base: Path) -> list[Path]:
    return sorted((base / "output").iterdir())


def test_the_whole_way(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(processing__languages="eng")
    scanner.feed(Receipt(angle=4, back=synthetic.BACK, shine=0.15))
    folder = workflow.scan(config)
    assert folder is not None
    assert workflow.process_pending(config)
    (pdf,) = finished(base)
    assert pdf.name == f"receipt_{folder.name}.pdf"
    assert len(pictures(pdf)) == 2
    assert "273,45" in text(pdf)
    assert list((base / "work").iterdir()) == [], "nothing is left"
    assert kinds(config) == ["scanned", "finished"]
    assert (base / "events" / events.PREVIEW).read_bytes() == pdf.read_bytes()
    archived = sorted(path.name for path in (base / "archive").iterdir())
    assert archived == [f"receipt_{folder.name}{end}" for end in (".json", "_page_001.jpg", "_page_002.jpg")]
    description = json.loads((base / "archive" / archived[0]).read_text(encoding="utf-8"))
    assert description["pages"] == archived[1:]
    assert description["profile"] == "canon-p208ii"


def test_reprocessing_gives_the_same(base: Path, scanner: FakeScanner, configure: Configure, tmp_path: Path) -> None:
    config = configure(processing__languages="eng", archive__format="png")
    scanner.feed(Receipt(angle=-3))
    workflow.scan(config)
    workflow.process_pending(config)
    (pdf,) = finished(base)
    again = tmp_path / "again & 'again'"
    options = ["--set", "processing.languages=eng", "reprocess", "--output", str(again)]
    assert cli.main(options) == 0
    assert (again / pdf.name).read_bytes() == pdf.read_bytes(), "a lossless archive gives the same file"
    assert cli.main([*options, "no-such-scan"]) == 1
    assert cli.main(["reprocess", "--output", str(base / "output")]) == 2


@pytest.mark.parametrize(("code", "kind"), [(4, "rejected"), (6, "jam"), (7, "no_paper"), (8, "cover_open")])
def test_nothing_scanned(base: Path, scanner: FakeScanner, configure: Configure, code: int, kind: str) -> None:
    config = configure(capture__attempts=2)
    events.request_fine(config.folders.events)
    scanner.answer(code)
    assert workflow.scan(config) is None
    assert kinds(config) == ["fine_started", kind]
    assert list((base / "work").iterdir()) == []
    assert events.fine_requested(config.folders.events, 15), "the request still stands"


def test_a_cancelled_scan(base: Path, scanner: FakeScanner, configure: Configure, tmp_path: Path) -> None:
    config = configure(processing__languages="eng")
    events.request_fine(config.folders.events)
    scanner.feed(Receipt())
    scanner.answer(8)
    assert workflow.scan(config) is None
    assert kinds(config) == ["fine_started", "cancelled"], "neither the sound for the next one nor a PDF to look at"
    assert list((base / "work").iterdir()) == [] and finished(base) == []
    assert events.fine_requested(config.folders.events, 15), "the request still stands"
    assert len(list((base / "archive").iterdir())) == 3, "the pages and their description"
    again = tmp_path / "again"
    assert cli.main(["--set", "processing.languages=eng", "reprocess", "--output", str(again)]) == 0
    assert len(list(again.glob("*.pdf"))) == 1, "nothing is lost if the paper had been through already"


def test_a_cancelled_scan_without_an_archive(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(folders__archive=str(base / "missing"))
    scanner.feed(Receipt())
    scanner.answer(8, 0)
    assert workflow.scan(config) is None
    assert workflow.scan(config) is not None, "the next scan is not disturbed"


def test_fine_scan(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure()
    events.request_fine(config.folders.events)
    scanner.feed(Receipt())
    folder = workflow.scan(config)
    assert folder is not None
    assert "'600'" in scanner.calls()[0]
    assert job.read_description(folder / job.DESCRIPTION).fine
    assert not events.fine_requested(config.folders.events, 15)


def test_too_long(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(capture__length_mm=130)
    lines = [f"Vare {number}   {number},95" for number in range(23)]
    scanner.feed(Receipt(front=lines, length_mm=125))
    folder = workflow.scan(config)
    assert folder is not None
    description = job.read_description(folder / job.DESCRIPTION)
    assert not workflow.too_long(folder, description, config), "print near the end is not enough"
    job.write(folder, job.Job(**{**description.__dict__, "jammed": True}))
    assert workflow.too_long(folder, job.read_description(folder / job.DESCRIPTION), config)
    scanner.feed(Receipt(front=lines[:10], length_mm=125))
    scanner.answer(6)
    short = workflow.scan(config)
    assert short is not None
    assert not workflow.too_long(short, job.read_description(short / job.DESCRIPTION), config), "a jam is not enough"


def test_the_scanner_stopped_too_early(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(processing__languages="eng")
    scanner.feed(Receipt(angle=10), stop_mm=70)
    workflow.scan(config)
    assert workflow.process_pending(config)
    assert len(finished(base)) == 1, "what there is, is delivered"
    assert kinds(config) == ["scanned", "finished", "cut_off"]


def test_a_receipt_as_long_as_the_scan(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(processing__languages="eng", capture__length_mm=70)
    scanner.feed(Receipt(), stop_mm=70)
    workflow.scan(config)
    assert workflow.process_pending(config)
    assert kinds(config) == ["scanned", "finished"], "no room below the paper, and no jam: it just fits"


def test_a_scan_that_cannot_be_processed(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(processing__attempts=2)
    scanner.feed(Receipt())
    first = workflow.scan(config)
    assert first is not None
    (first / "page_001.pnm").write_bytes(b"P6 garbage")
    second = workflow.scan(config)
    assert second is not None
    assert not workflow.process_pending(config)
    assert len(finished(base)) == 1, "the other scan is done all the same"
    assert first.exists(), "kept for another attempt"
    assert not workflow.process_pending(config)
    assert not first.exists()
    assert (base / "work" / job.FAILED / first.name / "page_002.pnm").exists(), "put aside, not lost"
    assert workflow.process_pending(config)
    assert kinds(config) == ["scanned", "scanned", "failed", "finished", "failed"]


def test_a_folder_that_is_missing_for_a_while(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure()
    scanner.feed(Receipt())
    workflow.scan(config)
    (base / "output").rmdir()
    assert not workflow.process_pending(config)
    (base / "output").mkdir()
    assert workflow.process_pending(config)
    assert len(finished(base)) == 1


def test_without_an_archive(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    config = configure(folders__archive="")
    scanner.feed(Receipt())
    workflow.scan(config)
    assert workflow.process_pending(config)
    assert list((base / "archive").iterdir()) == []


def run(*arguments: str) -> subprocess.CompletedProcess[str]:
    """The program as its users start it. The configuration comes from the environment."""
    environment = {**os.environ, "PYTHONPATH": str(SOURCE)}
    command = [sys.executable, "-m", "receiptscan", *arguments]
    return subprocess.run(command, env=environment, capture_output=True, text=True, timeout=60, check=False)


def wait_for(condition: Callable[[], bool], seconds: float = 60) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "took too long"
        time.sleep(0.1)


def test_three_receipts_in_quick_succession(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    configure()
    scanner.feed(Receipt())
    results: list[int] = []
    threads = [threading.Thread(target=lambda: results.append(run("scan").returncode)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [0, 0, 0]
    wait_for(lambda: len([path for path in finished(base) if path.suffix == ".pdf"]) == 3)
    wait_for(lambda: list((base / "work").iterdir()) == [])
    assert len({path.name for path in finished(base)}) == 3


def test_exit_codes(base: Path, scanner: FakeScanner, configure: Configure) -> None:
    configure()
    scanner.answer(7)
    assert run("scan").returncode == 1
    done = run("--set", "trim.width=3", "scan")
    assert done.returncode == 2
    assert "trim.width" in done.stderr
    assert "Traceback" not in done.stderr
    missing = run("--set", 'capture.command=["no-such-program"]', "scan")
    assert missing.returncode == 1
    assert "no-such-program" in missing.stderr
    assert list((base / "work").iterdir()) == []
    assert run("config", "check").returncode == 0
    assert run("fine").returncode == 0
    assert (base / "events" / events.FINE_REQUEST).exists()


def test_what_the_doctor_says(base: Path, configure: Configure) -> None:
    configure(processing__languages="eng")
    good = run("--set", "processing.languages=eng", "doctor")
    assert good.returncode == 0, good.stdout
    bad = run("--set", "processing.languages=xxx", "--set", "folders.output=/no/such/folder", "doctor")
    assert bad.returncode == 1
    assert "xxx" in bad.stdout and "/no/such/folder" in bad.stdout


def test_ids_follow_the_clock(base: Path) -> None:
    folder = job.create_folder(base / "work")
    made = job.time_of(folder.name)
    assert made is not None
    assert job.time_of("other") is None
    assert abs((datetime.datetime.now() - made).total_seconds()) < 5


STRESS = """
import sys
from pathlib import Path
from receiptscan import job, settings, workflow

def quick(folder, config):
    # Instead of the image work: one line per job, so that a job done twice or never shows.
    with (config.folders.output / "done").open("a") as done:
        done.write(folder.name + "\\n")

workflow.process = quick
config = settings.load()
for _ in range(40):
    folder = job.create_folder(config.folders.work)
    (folder / "page_001.pnm").write_bytes(b"x")
    job.write(folder, job.Job(folder.name, ("page_001.pnm",), 300))
    print(folder.name)
    if not workflow.process_pending(config, first=folder):
        sys.exit("a job failed")
"""


def test_many_processes_at_once(base: Path, configure: Configure) -> None:
    configure()
    environment = {**os.environ, "PYTHONPATH": str(SOURCE)}
    command = [sys.executable, "-c", STRESS]
    running = [
        subprocess.Popen(command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(6)
    ]
    results = [process.communicate(timeout=60) for process in running]
    assert [process.returncode for process in running] == [0] * 6, results
    made = sorted(line for output, _ in results for line in output.split())
    done = sorted((base / "output" / "done").read_text(encoding="utf-8").split())
    assert done == made, "every job once"
    assert list((base / "work").iterdir()) == [], "nothing is left"
