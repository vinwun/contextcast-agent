import io
import wave

import numpy as np

from ctxcast.recording.sound import tone


def samples(wav: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(wav)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), "<i2")


def test_volume_scale_and_soft_edges() -> None:
    full, quiet = samples(tone(440, 100, 100)), samples(tone(440, 100, 30))
    assert 30000 < np.abs(full).max() <= 32767
    assert abs(np.abs(quiet).max() / np.abs(full).max() - 0.09) < 0.01  # (30/100)^2
    assert abs(int(full[0])) < 50 and abs(int(full[-1])) < 50  # fades in and out: no click


def test_volume_zero_is_silent() -> None:
    assert tone(440, 100, 0) == b""
