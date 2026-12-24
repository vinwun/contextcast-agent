"""Short spoken announcements from the triage, played by the recorder.

``ctxcast say`` puts a text in a queue folder; the recorder's speaker thread speaks the
texts one after the other. Pressing the record key stops what is being said and drops
the rest: the user is talking again, and the triage will answer the new clip anyway.
Nothing is said while a clip is being recorded.

Voices: Microsoft's online voices through edge-tts (natural; the text goes to Microsoft),
or the computer's own voice, also when edge-tts cannot be reached.
"""

import asyncio
import io
import itertools
import json
import logging
import os
import subprocess
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ctxcast.recording.screen import NO_WINDOW
from ctxcast.session import STATE_DIR

log = logging.getLogger(__name__)

QUEUE_DIR = STATE_DIR / "speech"
EDGE_TIMEOUT = 8.0  # seconds; then the computer's own voice speaks instead

# Edge voices for common languages; other languages take the first voice listed for them.
EDGE_VOICES = {
    "de": "de-DE-KatjaNeural",
    "en": "en-US-AriaNeural",
    "fr": "fr-FR-DeniseNeural",
    "es": "es-ES-ElviraNeural",
    "it": "it-IT-ElsaNeural",
    "nl": "nl-NL-ColetteNeural",
    "pl": "pl-PL-ZofiaNeural",
    "pt": "pt-BR-FranciscaNeural",
}


_counter = itertools.count()


def enqueue(text: str, language: str = "", folder: Path = QUEUE_DIR) -> Path:
    """Queue ``text``; ``language`` (like "de") picks the voice, else the last clip's."""
    folder.mkdir(parents=True, exist_ok=True)
    # the clock can be coarse on Windows: process id and a counter keep names apart
    path = folder / f"{time.time_ns():020d}-{os.getpid()}-{next(_counter):06d}.txt"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"text": text, "language": language}), encoding="utf-8")
    tmp.replace(path)  # the speaker never reads half a text
    return path


def clear(folder: Path = QUEUE_DIR) -> None:
    for path in folder.glob("*.txt"):
        path.unlink(missing_ok=True)


def scale(wav: bytes, volume: int) -> bytes:
    """16-bit WAV data at ``volume`` (0 to 100; perceived loudness, like the tones)."""
    with wave.open(io.BytesIO(wav)) as f:  # piped from ffmpeg: no length in the header
        channels, rate = f.getnchannels(), f.getframerate()
        samples = np.frombuffer(f.readframes(len(wav)), "<i2")
    louder = (samples * (volume / 100) ** 2).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(louder.tobytes())
    return out.getvalue()


def edge_voice(language: str, voice: str = "") -> str:
    if voice:
        return voice
    if language in EDGE_VOICES:
        return EDGE_VOICES[language]
    import edge_tts

    voices = asyncio.run(edge_tts.list_voices())
    for entry in voices:
        if entry["Locale"].split("-")[0] == language:
            return entry["ShortName"]
    return EDGE_VOICES["en"]


def edge_speech(text: str, voice: str) -> bytes:
    """WAV data from Microsoft's online voices."""
    import edge_tts

    async def fetch() -> bytes:
        mp3 = b""
        async for chunk in edge_tts.Communicate(text, voice).stream():
            if chunk["type"] == "audio":
                mp3 += chunk["data"]
        return mp3

    mp3 = asyncio.run(asyncio.wait_for(fetch(), EDGE_TIMEOUT))
    if not mp3:
        raise RuntimeError("edge-tts returned no audio")
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "wav", "-acodec", "pcm_s16le", "pipe:1"],
        input=mp3,
        capture_output=True,
        check=True,
        creationflags=NO_WINDOW,  # the recorder has no console: no flashing window
    )
    return done.stdout


class Speaker:
    """Speaks queued texts on its own thread."""

    def __init__(
        self,
        engine: str,
        voice: str,
        volume: int,
        language: Callable[[], str],
        system_speech: Callable[[str, str], bytes],
        play: Callable[[bytes], None],
        stop_playing: Callable[[], None],
        folder: Path = QUEUE_DIR,
    ) -> None:
        self._engine, self._voice, self._volume = engine, voice, volume
        self._language = language
        self._system_speech, self._play, self._stop_playing = system_speech, play, stop_playing
        self._folder = folder
        self._recording = threading.Event()
        self._closed = threading.Event()
        self._generation = 0  # counts interruptions, so a text made meanwhile is dropped
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        clear(self._folder)  # texts from before this recorder are stale
        self._thread.start()

    def recording(self, active: bool) -> None:
        """Called when a clip starts (stops speech, drops the rest) and when it ends."""
        if active:
            self._generation += 1
            self._recording.set()
            clear(self._folder)
            self._stop_playing()
        else:
            self._recording.clear()

    def close(self) -> None:
        self._closed.set()
        self._stop_playing()
        self._thread.join(timeout=2)

    def _loop(self) -> None:
        if self._engine == "edge":
            try:
                import edge_tts  # noqa: F401  (slow first import: not with the first text)
            except ImportError:
                self._engine = "system"
        while not self._closed.wait(0.2):
            if self._recording.is_set():
                continue
            texts = sorted(self._folder.glob("*.txt"))
            if not texts:
                continue
            try:
                entry = json.loads(texts[0].read_text(encoding="utf-8"))
                text, language = entry["text"].strip(), entry.get("language", "")
            except (OSError, ValueError, KeyError, AttributeError):
                continue
            finally:
                texts[0].unlink(missing_ok=True)
            generation = self._generation
            try:
                wav = scale(self._speech(text, language or self._language()), self._volume)
                if generation == self._generation and not self._recording.is_set():
                    self._play(wav)
            except Exception:  # one failed announcement must not end the speaker
                log.exception("could not speak %r", text)

    def _speech(self, text: str, language: str) -> bytes:
        if self._engine == "edge":
            try:
                return edge_speech(text, edge_voice(language, self._voice))
            except Exception as exc:  # offline, or the service changed
                log.info("edge-tts failed (%s), using the computer's voice", exc)
        return self._system_speech(text, language)
