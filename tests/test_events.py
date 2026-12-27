"""Notes to the desktop."""

from __future__ import annotations

import os
from pathlib import Path

from receiptscan import events, messages
from receiptscan.events import Event


def test_in_order_and_once(base: Path) -> None:
    folder = base / "events"
    sent = [Event("finished", "1", "a.pdf"), Event("jam", "2"), Event("finished", "3", "c.pdf")]
    for event in sent:
        events.send(folder, event)
    assert events.take(folder) == sent
    assert events.take(folder) == []


def test_old_and_damaged_notes_are_dropped(base: Path) -> None:
    folder = base / "events"
    events.send(folder, Event("jam", "old"))
    (old,) = folder.glob("event-*")
    os.utime(old, (1000, 1000))
    for number, text in enumerate(("{", "[]", '{"kind": "jam", "other": 1}', '{"kind": "surprise"}')):
        (folder / f"event-{number}.json").write_text(text, encoding="utf-8")
    (folder / "event-9.json").write_bytes(b"\xff\xfe")
    assert events.take(folder) == []
    assert not list(folder.iterdir()), "what stays would start the desktop part again and again"


def test_a_missing_folder_does_not_stop_the_scan(tmp_path: Path) -> None:
    events.send(tmp_path / "missing", Event("jam"))


def test_fine_request(base: Path) -> None:
    folder = base / "events"
    assert not events.fine_requested(folder, 15)
    events.request_fine(folder)
    assert events.fine_requested(folder, 15)
    os.utime(folder / events.FINE_REQUEST, (1000, 1000))
    assert not events.fine_requested(folder, 15)
    events.clear_fine_request(folder)
    events.clear_fine_request(folder)
    assert not (folder / events.FINE_REQUEST).exists()


def test_every_language_says_everything() -> None:
    assert {"da", "en"} <= set(messages.languages())
    for language in messages.languages():
        for kind in events.KINDS:
            if kind not in events.SILENT:
                title, text = messages.text(language, kind, "18:30")
                assert title and text and "{" not in title + text
