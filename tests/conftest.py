"""What several tests need: folders with awkward names, a configuration, a scanner of paper and glue."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

# The program is tested from the source. (The setting "pythonpath" needs pytest 7; Ubuntu 22.04 has 6.)
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import synthetic
from receiptscan import settings

ODD_NAME = "-Køb & 'salg' \"100%\" $HOME *;`x` <æøå>\\"
"""Folder name with everything that breaks careless programs."""

FAKE_SCANNER = """
# Usage: fake.py <folder with the state> <arguments that are written down>
import pathlib, shutil, sys, time
state = pathlib.Path(sys.argv[1])
with (state / "calls").open("a") as calls:
    calls.write(repr(sys.argv[2:]) + "\\n")
codes = (state / "codes").read_text().split()
if codes[1:]:
    (state / "codes").write_text(" ".join(codes[1:]))
if (state / "slow").exists():
    time.sleep(60)
if codes[0] not in ("4", "7"):
    for page in sorted((state / "paper").iterdir()):
        shutil.copy(page, page.name)
print("fake scanner: code", codes[0])
sys.exit(int(codes[0]))
"""


class FakeScanner:
    """A scan program that delivers prepared pages and exit codes."""

    def __init__(self, state: Path) -> None:
        self.state = state
        (state / "paper").mkdir(parents=True)
        (state / "fake.py").write_text(FAKE_SCANNER, encoding="utf-8")
        self.answer(0)

    @property
    def command(self) -> list[str]:
        return [sys.executable, "-I", str(self.state / "fake.py"), str(self.state), "{device}", "{dpi}", "{length_mm}"]

    def answer(self, *codes: int) -> None:
        """Exit codes of the next calls; the last one stays."""
        (self.state / "codes").write_text(" ".join(map(str, codes)), encoding="ascii")

    def feed(self, receipt: synthetic.Receipt, stop_mm: float = 0) -> None:
        """Puts a receipt into the feeder. ``stop_mm``: the scanner stops there, before the paper ends."""
        pages = synthetic.scan(receipt)
        synthetic.save(synthetic.stop_early(pages, stop_mm) if stop_mm else pages, self.state / "paper")

    def calls(self) -> list[str]:
        path = self.state / "calls"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.fixture
def scanner(tmp_path: Path) -> FakeScanner:
    return FakeScanner(tmp_path / "scanner" / ODD_NAME)


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """The folders of the program, below a folder with an awkward name."""
    folder = tmp_path / ODD_NAME
    for name in ("work", "output", "archive", "events"):
        (folder / name).mkdir(parents=True)
    return folder


@pytest.fixture
def configure(base: Path, scanner: FakeScanner, monkeypatch: pytest.MonkeyPatch) -> Callable[..., settings.Config]:
    """Writes a configuration file and loads it, with some values changed."""
    monkeypatch.delenv("SCANBD_DEVICE", raising=False)

    def load(**changes: object) -> settings.Config:
        lines = ['profile = "canon-p208ii"', "[folders]"]
        lines += [f"{name} = {settings.as_toml(base / name)}" for name in ("work", "output", "archive", "events")]
        lines += ["[capture]", f"command = {settings.as_toml(tuple(scanner.command))}", "retry_pause = 0"]
        file = base / "config.toml"
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        monkeypatch.setenv(settings.FILE_VARIABLE, str(file))
        return settings.load(assignments=[f"{name.replace('__', '.')}={value}" for name, value in changes.items()])

    return load
