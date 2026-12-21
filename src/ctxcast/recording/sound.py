"""Short, soft start and stop tones, generated as WAV data."""

import io
import wave

import numpy as np

RATE = 44_100
START = (880.0, 90)  # (Hz, ms): higher tone when recording starts
STOP = (587.0, 90)  # lower tone when it stops


def tone(frequency: float, ms: int, volume: int) -> bytes:
    """A sine tone with a smooth fade in and out (no click), as WAV bytes.

    ``volume`` runs from 0 to 100 relative to the system volume. Loudness is perceived
    roughly logarithmically, so the amplitude grows with the square of the volume: equal
    steps sound like equal changes. Volume 0 gives no data at all.
    """
    if volume <= 0:
        return b""
    n = int(RATE * ms / 1000)
    t = np.arange(n) / RATE
    envelope = np.sin(np.pi * np.arange(n) / n) ** 2
    samples = np.sin(2 * np.pi * frequency * t) * envelope * (volume / 100) ** 2
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((samples * 32767).astype("<i2").tobytes())
    return buffer.getvalue()
