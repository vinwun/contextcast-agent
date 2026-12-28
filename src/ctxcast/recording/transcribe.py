"""Speech to text with faster-whisper: sentences with word timestamps."""

import logging
import os
import sys
from pathlib import Path

import numpy as np

from ctxcast.recording.audio import RATE
from ctxcast.recording.clip import Segment, Word

log = logging.getLogger(__name__)

# People say at most about 6-8 words a second. Whisper sometimes ends a clip that stops
# mid-sentence with made-up text squeezed into a few hundredths of a second ("Vielen
# Dank.", the last words repeated over and over).
MAX_WORDS_PER_SECOND = 10


def spoken(start: float, end: float, text: str) -> bool:
    """False for a segment of several words too fast to have been said. A single word is
    kept: real ones sometimes get a timestamp of almost no length."""
    words = len(text.split())
    return words < 2 or words <= MAX_WORDS_PER_SECOND * (end - start)


class Transcriber:
    """Loads the model once; ``device='auto'`` uses the GPU if CUDA works, else the CPU."""

    def __init__(self, model: str, device: str, language: str) -> None:
        """``language`` is a code like "de", or "auto" to detect it per clip."""
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        _add_cuda_dlls()
        from faster_whisper import WhisperModel

        self._language = None if language == "auto" else language
        if device in ("auto", "cuda"):
            try:
                self._model = WhisperModel(model, device="cuda", compute_type="float16")
                self._warm_up()  # missing CUDA libraries only show up on first use
                log.info("whisper %s on GPU", model)
                return
            except Exception as exc:
                if device == "cuda":
                    raise
                log.info("GPU not usable (%s), whisper runs on the CPU", exc)
        self._model = WhisperModel(model, device="cpu", compute_type="int8")
        log.info("whisper %s on CPU", model)

    def transcribe(self, audio: np.ndarray) -> tuple[str, list[Segment]]:
        """The (detected) language and the segments."""
        if audio.size == 0:
            return self._language or "", []
        segments, info = self._model.transcribe(
            audio, language=self._language, word_timestamps=True, vad_filter=True
        )
        return info.language, [
            Segment(
                s.start,
                s.end,
                s.text.strip(),
                tuple(Word(w.start, w.end, w.word.strip()) for w in s.words or ()),
            )
            for s in segments
            if s.text.strip() and spoken(s.start, s.end, s.text)
        ]

    def _warm_up(self) -> None:
        segments, _ = self._model.transcribe(np.zeros(RATE, np.float32), language=self._language)
        list(segments)


def _add_cuda_dlls() -> None:
    """Make the DLLs of the nvidia-* pip packages (extra 'cuda') findable on Windows."""
    if sys.platform != "win32":
        return
    try:
        import nvidia
    except ImportError:
        return
    for base in nvidia.__path__:
        for bin_dir in Path(base).glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
