"""The part that runs on the desktop: shows finished scans and messages, and plays sounds.

It is started whenever the folder for notes changes (packaging/systemd), reads the notes and
ends. There is one message at a time: a new one takes the place of the last, and a request that
has been met is taken away, so that nothing old stays on the screen. The sounds are for a person who
looks at the scanner and not at the screen: one for "feed the next one", one for "this needs a look".
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Iterable, Iterator
from pathlib import Path

from . import events, messages, sounds
from .capture import fill_in
from .settings import Config, Desktop

log = logging.getLogger("receiptscan")

STANDING = {"too_long", "cut_off", "jam", "rejected", "failed"}
"""Messages that stay until something is done about them."""
GOOD = {"scanned", "fine_finished"}
TROUBLE = STANDING | {"no_paper", "cover_open", "cancelled", "look_at"}
"""Which kinds of event have which sound. The others have none."""
TIMEOUT = 20


def cache_folder() -> Path:
    """Where the shown PDF and the number of the last message are kept."""
    base = os.environ.get("XDG_CACHE_HOME")
    folder = (Path(base) if base else Path.home() / ".cache") / "receiptscan"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextlib.contextmanager
def _alone(folder: Path) -> Iterator[None]:
    """Waits until no other copy of this part is at work."""
    with (folder / "lock").open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _run(command: list[str]) -> str:
    """Output of a program; empty if it fails. A missing notification service is no reason to stop."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        log.warning("%s: %s", command[0], error)
        return ""
    if done.returncode:
        log.warning("%s: %s", command[0], done.stderr.strip())
        return ""
    return done.stdout.strip()


class Message:
    """The one message on the screen."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / "message.json"
        self.number, self.kind = 0, ""
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            values = json.loads(self._path.read_text(encoding="utf-8"))
            self.number, self.kind = int(values["number"]), str(values["kind"])

    def show(self, kind: str, title: str, text: str) -> None:
        """Puts a message in the place of the one before."""
        command = ["notify-send", "--print-id", "--app-name=Scanner", "--icon=scanner"]
        command.append("--urgency=critical" if kind in STANDING else "--urgency=normal")
        if self.number:
            command.append(f"--replace-id={self.number}")
        answer = _run([*command, "--", title, text])
        if answer.isdigit():
            self.number, self.kind = int(answer), kind
            self._path.write_text(json.dumps({"number": self.number, "kind": kind}), encoding="utf-8")

    def clear(self) -> None:
        """Takes a standing message away."""
        if self.kind not in STANDING:
            return
        _run(
            [
                "gdbus",
                "call",
                "--session",
                "--dest=org.freedesktop.Notifications",
                "--object-path=/org/freedesktop/Notifications",
                "--method=org.freedesktop.Notifications.CloseNotification",
                str(self.number),
            ]
        )
        self.number, self.kind = 0, ""
        self._path.unlink(missing_ok=True)


def scan_time(scan: str) -> str:
    """18:30 from 20261224_183000."""
    match = re.match(r"\d{8}_(\d\d)(\d\d)", scan)
    return f"{match[1]}:{match[2]}" if match else ""


def show_pdf(source: Path, name: str, folder: Path, viewer: tuple[str, ...]) -> None:
    """Opens a copy of the newest PDF; the copy before is deleted."""
    if not viewer:
        return
    place = folder / "shown"
    place.mkdir(exist_ok=True)
    target = place / (Path(name).name or "scan.pdf")
    try:
        for old in place.iterdir():
            old.unlink()
        shutil.copyfile(source, target)
        command = fill_in(viewer, {"file": str(target)})
        # The window outlives this program, also when that is a systemd service.
        if shutil.which("systemd-run"):
            command = ["systemd-run", "--user", "--collect", "--quiet", "--", *command]
        subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
    except OSError as error:
        log.warning("cannot show %s: %s", name, error)


def play(kinds: Iterable[str], settings: Desktop, folder: Path) -> None:
    """Plays the sounds for these kinds of event, one after the other, each of them once."""
    if not settings.player:
        return
    names = ["good" if kind in GOOD else "trouble" for kind in kinds if kind in GOOD | TROUBLE]
    chosen = {"good": (settings.good_sound, sounds.PING), "trouble": (settings.trouble_sound, sounds.PONG)}
    for name in dict.fromkeys(names):
        file, bell = chosen[name]
        if file == Path():
            file = folder / f"{name}.wav"
            file.write_bytes(sounds.as_wav(bell))
        _run(fill_in(settings.player, {"file": str(file)}))


def run(config: Config) -> None:
    """Reads all notes, and shows and plays what they say."""
    folder = cache_folder()
    with _alone(folder):
        found = events.take(config.folders.events)
        finished = [event for event in found if event.kind in ("finished", "fine_finished")]
        if finished:
            show_pdf(config.folders.events / events.PREVIEW, finished[-1].file, folder, config.desktop.viewer)
        message = Message(folder)
        spoken = [event for event in found if event.kind not in events.SILENT]
        if spoken:
            language = messages.choose_language(config.desktop.language)
            last = spoken[-1]
            message.show(last.kind, *messages.text(language, last.kind, scan_time(last.scan), last.about))
        elif finished:
            message.clear()
    # Last, because it takes a second: nothing on the screen should wait for it.
    play((event.kind for event in found), config.desktop, folder)
