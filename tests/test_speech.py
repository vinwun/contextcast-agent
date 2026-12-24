import io
import threading
import time
import wave
from pathlib import Path

import numpy as np

from ctxcast.recording import speech


def wav(samples: list[int]) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(np.array(samples, "<i2").tobytes())
    return out.getvalue()


def samples(data: bytes) -> list[int]:
    with wave.open(io.BytesIO(data)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").tolist()


def test_scale_follows_perceived_loudness() -> None:
    assert samples(speech.scale(wav([1000, -2000]), 50)) == [250, -500]
    assert samples(speech.scale(wav([1000]), 100)) == [1000]


class Fake:
    """A speaker whose voice returns the text and whose playback records it."""

    def __init__(self, folder: Path, slow: float = 0.0) -> None:
        self.said: list[str] = []
        self.made = threading.Event()
        self.slow = slow
        self.speaker = speech.Speaker(
            "system", "", 100, lambda: "de", self.voice, self.play, lambda: None, folder
        )

    def voice(self, text: str, language: str) -> bytes:
        self.made.set()
        time.sleep(self.slow)
        return wav([len(text)])

    def play(self, data: bytes) -> None:
        self.said.append(str(samples(data)[0]))


def wait_for(condition, seconds: float = 3.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_texts_are_spoken_in_order_and_stale_ones_dropped(tmp_path: Path) -> None:
    speech.enqueue("old", folder=tmp_path)  # from before the recorder started
    fake = Fake(tmp_path)
    fake.speaker.start()
    for text in ("a", "bb", "ccc"):
        speech.enqueue(text, folder=tmp_path)
    assert wait_for(lambda: len(fake.said) == 3)
    fake.speaker.close()
    assert fake.said == ["1", "2", "3"]


def test_recording_interrupts_and_drops_the_rest(tmp_path: Path) -> None:
    fake = Fake(tmp_path, slow=0.5)
    fake.speaker.start()
    speech.enqueue("first", folder=tmp_path)
    speech.enqueue("second", folder=tmp_path)
    assert fake.made.wait(3)
    fake.speaker.recording(True)  # while "first" is being made
    speech.enqueue("during", folder=tmp_path)  # arrives while the user talks: said afterwards
    time.sleep(0.8)
    assert fake.said == []
    fake.speaker.recording(False)
    speech.enqueue("after", folder=tmp_path)
    assert wait_for(lambda: len(fake.said) == 2)
    fake.speaker.close()
    assert fake.said == ["6", "5"]  # "first" and "second" are gone


def test_the_text_language_picks_the_voice(tmp_path: Path) -> None:
    languages: list[str] = []
    speaker = speech.Speaker(
        "system",
        "",
        100,
        lambda: "en",
        lambda text, language: languages.append(language) or wav([1]),
        lambda data: None,
        lambda: None,
        tmp_path,
    )
    speaker.start()
    speech.enqueue("Hallo", "de", folder=tmp_path)
    speech.enqueue("Hello", folder=tmp_path)  # no language given: the last clip's
    assert wait_for(lambda: len(languages) == 2)
    speaker.close()
    assert languages == ["de", "en"]
