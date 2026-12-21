import numpy as np

from ctxcast.recording.audio import RATE, align


def test_align_pads_silence_for_late_audio() -> None:
    audio = np.ones(RATE, np.float32)
    aligned = align(audio, 0.5)
    assert len(aligned) == RATE + RATE // 2
    assert aligned[: RATE // 2].max() == 0.0


def test_align_cuts_audio_that_started_before_the_video() -> None:
    audio = np.arange(RATE, dtype=np.float32)
    assert align(audio, -0.25)[0] == RATE // 4
