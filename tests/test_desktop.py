"""The desktop part, with programs that only write down how they were called."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from receiptscan import desktop, events, messages
from receiptscan.events import Event
from receiptscan.settings import Config

RECORDER = """#!{python} -I
import pathlib, sys
folder = pathlib.Path(__file__).parent
with (folder / "calls").open("a") as calls:
    calls.write(repr([pathlib.Path(sys.argv[0]).name, *sys.argv[1:]]) + "\\n")
if pathlib.Path(sys.argv[0]).name == "notify-send":
    print(41)
"""


@pytest.fixture
def calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[list[str]]]:
    """Puts the recorders in front of the real programs; gives what was called since the last time."""
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("notify-send", "gdbus", "systemd-run"):
        (folder / name).write_text(RECORDER.replace("{python}", sys.executable), encoding="utf-8")
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LANGUAGE", "")
    monkeypatch.setenv("LC_ALL", "da_DK.UTF-8")

    def take() -> list[list[str]]:
        path = folder / "calls"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        path.unlink(missing_ok=True)
        return [eval(line) for line in lines]  # noqa: S307 - written by the recorder above

    return take


def test_language() -> None:
    assert messages.choose_language("da") == "da"
    assert messages.choose_language("xx") == "en"


def test_language_of_the_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "da_DK.UTF-8")
    assert messages.choose_language() == "da"
    monkeypatch.setenv("LANGUAGE", "sv:en")
    assert messages.choose_language() == "en"


def test_a_message_replaces_the_one_before(configure: Callable[..., Config], calls: Callable[[], list[list[str]]]) -> None:
    config = configure()
    events.send(config.folders.events, Event("too_long", "20261224_183000", "a.pdf"))
    desktop.run(config)
    (first,) = calls()
    assert first[0] == "notify-send"
    assert "--urgency=critical" in first
    assert first[-2] == messages.text("da", "too_long", "")[0]
    assert "18:30" in first[-1]
    assert not any(argument.startswith("--replace-id") for argument in first)
    events.send(config.folders.events, Event("no_paper", "20261224_183100"))
    desktop.run(config)
    (second,) = calls()
    assert "--replace-id=41" in second


def test_a_good_scan_takes_the_message_away(
    base: Path, configure: Callable[..., Config], calls: Callable[[], list[list[str]]]
) -> None:
    config = configure(desktop__viewer='["viewer", "--unique", "{file}"]')
    events.send(config.folders.events, Event("jam", "20261224_183000"))
    desktop.run(config)
    calls()
    (base / "events" / events.PREVIEW).write_bytes(b"%PDF")
    events.send(config.folders.events, Event("finished", "20261224_183100", "../Køb 'x'.pdf"))
    desktop.run(config)
    done = {call[0]: call for call in wait(calls, 2)}
    assert done["gdbus"][-1] == "41"
    shown = Path(done["systemd-run"][-1])
    assert done["systemd-run"][-3:-1] == ["viewer", "--unique"]
    assert shown.parent == desktop.cache_folder() / "shown", "a name cannot lead elsewhere"
    assert shown.read_bytes() == b"%PDF"
    desktop.run(config)
    assert calls() == [], "nothing is shown twice"


def wait(calls: Callable[[], list[list[str]]], number: int) -> list[list[str]]:
    """The viewer is not waited for by the program, so the test has to."""
    found: list[list[str]] = []
    for _ in range(100):
        found += calls()
        if len(found) >= number:
            break
        time.sleep(0.05)
    return found


def test_without_a_desktop(configure: Callable[..., Config], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    config = configure()
    events.send(config.folders.events, Event("jam", "20261224_183000"))
    events.send(config.folders.events, Event("finished", "20261224_183000", "a.pdf"))
    desktop.run(config)
