"""Job folders: complete or not, one process each, nothing outside the folder."""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from receiptscan import job as jobs
from receiptscan.job import Job

NOW = datetime.datetime(2026, 12, 24, 18, 30, 0)
JOB = Job("20261224_183000", ("page_001.pnm", "page_002.pnm"), 300, profile="canon-p208ii")


def test_a_name_that_is_used_again(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Between opening and locking, another process finishes the job, and a new scan gets the same name."""
    folder = jobs.create_folder(base / "work", NOW)
    jobs.write(folder, JOB)
    real = fcntl.flock

    def slowly(handle: int, operation: int) -> None:
        monkeypatch.setattr(fcntl, "flock", real)
        jobs.remove(folder)
        assert jobs.create_folder(base / "work", NOW) == folder
        jobs.write(folder, JOB)
        real(handle, operation)

    monkeypatch.setattr(fcntl, "flock", slowly)
    with jobs.claimed(folder) as mine:
        assert not mine, "the lock is on the file of the old job"
    with jobs.claimed(folder) as mine:
        assert mine


def test_two_scans_in_one_second(base: Path) -> None:
    work = base / "work"
    names = [jobs.create_folder(work, NOW).name for _ in range(3)]
    assert names == ["20261224_183000", "20261224_183000_2", "20261224_183000_3"]


def test_written_and_read_again(base: Path) -> None:
    folder = jobs.create_folder(base / "work", NOW)
    assert jobs.pending(base / "work") == []
    jobs.write(folder, JOB)
    assert jobs.pending(base / "work") == [folder]
    assert jobs.read_description(folder / jobs.DESCRIPTION) == JOB


@pytest.mark.parametrize(
    "change",
    [
        {"pages": ["../../etc/passwd"]},
        {"pages": ["/etc/passwd"]},
        {"pages": [".."]},
        {"pages": []},
        {"pages": [1]},
        {"dpi": "300"},
        {"dpi": True},
        {"more": 1},
    ],
)
def test_bad_descriptions_are_refused(tmp_path: Path, change: dict[str, object]) -> None:
    good = {"id": "x", "pages": ["a.png"], "dpi": 300, "duplex": True, "profile": "", "jammed": False, "fine": False}
    path = tmp_path / jobs.DESCRIPTION
    path.write_text(json.dumps(good), encoding="utf-8")
    jobs.read_description(path)
    path.write_text(json.dumps({**good, **change}), encoding="utf-8")
    with pytest.raises(jobs.JobError):
        jobs.read_description(path)


@pytest.mark.parametrize("text", ["", "{", "[]", "null", "\x00"])
def test_damaged_descriptions_are_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / jobs.DESCRIPTION
    path.write_text(text, encoding="utf-8")
    with pytest.raises(jobs.JobError):
        jobs.read_description(path)


def test_only_one_process_has_a_job(base: Path) -> None:
    folder = jobs.create_folder(base / "work", NOW)
    jobs.write(folder, JOB)
    code = (
        "import sys; from pathlib import Path; from receiptscan import job\n"
        "with job.claimed(Path(sys.argv[1])) as mine: print(mine)"
    )
    environment = {**os.environ, "PYTHONPATH": str(Path(jobs.__file__).parent.parent)}

    def other() -> str:
        command = [sys.executable, "-c", code, str(folder)]
        return subprocess.run(command, env=environment, capture_output=True, text=True, check=True).stdout.strip()

    with jobs.claimed(folder) as mine:
        assert mine
        assert other() == "False"
    assert other() == "True"
    jobs.remove(folder)
    with jobs.claimed(folder) as mine:
        assert not mine


def test_attempts_and_setting_aside(base: Path) -> None:
    folder = jobs.create_folder(base / "work", NOW)
    jobs.write(folder, JOB)
    assert [jobs.count_attempt(folder) for _ in range(3)] == [1, 2, 3]
    target = jobs.set_aside(folder)
    assert target == base / "work" / "failed" / "20261224_183000"
    assert jobs.pending(base / "work") == []
    again = jobs.create_folder(base / "work", NOW)
    assert jobs.set_aside(again) != target


def test_interrupted_scans(base: Path) -> None:
    old, new = jobs.create_folder(base / "work", NOW), jobs.create_folder(base / "work", NOW)
    long_ago = old.stat().st_mtime - 2 * jobs.ABANDONED_SECONDS
    os.utime(old, (long_ago, long_ago))
    assert jobs.abandoned(base / "work") == [old]
    assert new.exists()
