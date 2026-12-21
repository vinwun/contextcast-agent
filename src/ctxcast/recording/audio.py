"""Microphone capture with sounddevice, 16 kHz mono float32 as whisper expects."""

import time
import wave
from pathlib import Path

import numpy as np

RATE = 16_000


class AudioRecorder:
    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self.started_at: float | None = None  # perf_counter time of the first sample

    def start(self) -> None:
        import sounddevice as sd

        self._stream = sd.InputStream(
            samplerate=RATE, channels=1, dtype="float32", callback=self._on_block
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        return np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)

    def _on_block(self, data: np.ndarray, frames: int, time_info: object, status: object) -> None:
        if self.started_at is None:
            self.started_at = time.perf_counter() - frames / RATE
        self._chunks.append(data[:, 0].copy())


def align(audio: np.ndarray, offset: float) -> np.ndarray:
    """Shift audio by ``offset`` seconds: pad silence in front, or cut the start if negative."""
    samples = round(abs(offset) * RATE)
    if offset >= 0:
        return np.concatenate([np.zeros(samples, audio.dtype), audio])
    return audio[samples:]


def write_wav(path: Path, audio: np.ndarray) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(pcm.tobytes())
