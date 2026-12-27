"""Two sounds of our own: a high, short "ping" and a low, long "pooong".

They are computed, so no sound files with a licence of their own are needed, and they come out the
same on every computer. A struck bell or gong is a sum of tones that do not fit together neatly
(partials); the higher ones fade sooner.
"""

from __future__ import annotations

import io
import wave
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

RATE = 44100
ATTACK = 0.004
"""Seconds until full loudness. A sound that starts at once begins with a click."""
RELEASE = 0.03
"""Seconds in which the rest fades to nothing at the end, for the same reason."""
PEAK = 0.6
"""Loudness of the loudest moment; 1 is the most a file can hold."""


@dataclass(frozen=True)
class Partial:
    """One of the tones in the sound of a bell."""

    ratio: float
    """How many times as high as the main tone."""
    loudness: float
    fade: float
    """Seconds until it has faded to about a third."""


@dataclass(frozen=True)
class Bell:
    """A bell that is struck once."""

    hertz: float
    seconds: float
    partials: Sequence[Partial]


PING = Bell(1319, 0.8, (Partial(1, 1, 0.22), Partial(2.76, 0.35, 0.09), Partial(5.4, 0.12, 0.04)))
"""All is well."""
PONG = Bell(147, 1.9, (Partial(1, 1, 0.75), Partial(1.51, 0.6, 0.55), Partial(2.02, 0.7, 0.4), Partial(2.9, 0.35, 0.2)))
"""Something needs a look. The upper partials carry it: small loudspeakers hardly play the main tone."""


def as_wav(bell: Bell) -> bytes:
    """The sound as a WAV file: one channel, 16 bit."""
    time = np.arange(round(bell.seconds * RATE)) / RATE
    sound = np.zeros_like(time)
    for partial in bell.partials:
        sound += partial.loudness * np.exp(-time / partial.fade) * np.sin(2 * np.pi * bell.hertz * partial.ratio * time)
    sound *= np.minimum(1, time / ATTACK) * np.minimum(1, (time[-1] - time) / RELEASE)
    samples = np.round(sound / np.abs(sound).max() * PEAK * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())
    return buffer.getvalue()
