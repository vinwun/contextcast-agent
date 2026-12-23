"""A clip on disk: its folder, transcript, frame choice and the message that announces it.

All times are seconds on the video's timeline (0 = first video frame).
"""

import json
import math
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

Point = tuple[int, int]
CursorSample = tuple[float, Point | None]


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    words: tuple[Word, ...] = ()


@dataclass(frozen=True)
class Frame:
    time: float
    name: str
    cursor: Point | None  # in the frame image's pixels; None if hidden or off screen


def ensure_data_dir(path: Path) -> None:
    """Create the data folder with a .gitignore that ignores the folder itself."""
    path.mkdir(parents=True, exist_ok=True)
    ignore = path / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")


def new_clip_dir(clips_dir: Path, now: datetime) -> Path:
    base = now.strftime("%Y-%m-%d_%H-%M-%S")
    path = clips_dir / base
    n = 2
    while path.exists():
        path = clips_dir / f"{base}-{n}"
        n += 1
    path.mkdir(parents=True)
    return path


def shift(segments: list[Segment], offset: float) -> list[Segment]:
    """Move segments and their words by ``offset`` seconds."""

    def word(w: Word) -> Word:
        return Word(w.start + offset, w.end + offset, w.text)

    return [
        Segment(s.start + offset, s.end + offset, s.text, tuple(word(w) for w in s.words))
        for s in segments
    ]


def split_sentences(segments: list[Segment], comma_after: float = 4.0) -> list[Segment]:
    """Split whisper segments into sentences; long clauses also split at commas.

    Whisper sometimes returns half a minute of speech as one segment, which would leave
    only one frame for all of it.
    """
    result: list[Segment] = []
    for segment in segments:
        if not segment.words:
            result.append(segment)
            continue
        chunk: list[Word] = []
        for word in segment.words:
            chunk.append(word)
            sentence_end = word.text.endswith((".", "?", "!"))
            long_clause = word.text.endswith(",") and word.end - chunk[0].start >= comma_after
            if sentence_end or long_clause:
                result.append(_joined(chunk))
                chunk = []
        if chunk:
            result.append(_joined(chunk))
    return result


def frame_times(
    duration: float, segments: list[Segment], min_gap: float = 0.5, max_gap: float = 5.0
) -> list[float]:
    """Start, end and the middle of each sentence, ``min_gap`` to ``max_gap`` apart."""
    end = max(0.0, duration - 0.1)  # the very last timestamp often has no decodable frame
    middles = (min(max((s.start + s.end) / 2, 0.0), end) for s in segments)
    times: list[float] = []
    for t in sorted([0.0, *middles, end]):
        t = round(t, 1)
        if times and t - times[-1] > max_gap:
            previous = times[-1]
            steps = math.ceil((t - previous) / max_gap)
            times += [round(previous + (t - previous) * k / steps, 1) for k in range(1, steps)]
        if not times or t - times[-1] >= min_gap:
            times.append(t)
    return times


def frame_name(t: float) -> str:
    return f"{t:04.1f}.jpg"


def cursor_at(samples: list[CursorSample], t: float) -> Point | None:
    """Cursor position of the sample nearest to ``t`` (samples sorted by time)."""
    if not samples:
        return None
    times = [s[0] for s in samples]
    i = bisect_left(times, t)
    nearest = min((j for j in (i - 1, i) if 0 <= j < len(samples)), key=lambda j: abs(times[j] - t))
    return samples[nearest][1]


def frame_scale(screen: tuple[int, int], video: tuple[int, int], frame_max_px: int) -> float:
    """Factor from screen pixels to the pixels of a frame taken from the (scaled) video."""
    frame_long = min(frame_max_px, max(video))
    return min(1.0, frame_long / max(screen))


def scale_point(point: Point | None, factor: float) -> Point | None:
    return None if point is None else (round(point[0] * factor), round(point[1] * factor))


def write_transcript(folder: Path, segments: list[Segment], language: str) -> None:
    """One line per sentence, words as [start, end, text]: compact to read."""
    lines = [
        json.dumps(
            {
                "start": round(s.start, 2),
                "end": round(s.end, 2),
                "text": s.text,
                "words": [[round(w.start, 2), round(w.end, 2), w.text] for w in s.words],
            },
            ensure_ascii=False,
        )
        for s in segments
    ]
    body = ",\n  ".join(lines)
    text = f'{{\n"language": {json.dumps(language)},\n"segments": [\n  {body}\n]\n}}\n'
    (folder / "transcript.json").write_text(text, encoding="utf-8")


def write_meta(folder: Path, meta: dict[str, Any]) -> None:
    _write_json(folder / "meta.json", meta)


def build_message(
    folder: Path, duration: float, segments: list[Segment], frames: list[Frame]
) -> str:
    lines = [f"[ctxcast clip {folder.name}, {duration:.1f} s]", f"folder: {folder}", "transcript:"]
    lines += [f"  {max(s.start, 0):5.1f}-{s.end:5.1f}  {s.text}" for s in segments]
    lines.append("frames:")
    for f in frames:
        cursor = f"cursor {f.cursor[0]},{f.cursor[1]}" if f.cursor else "cursor hidden"
        lines.append(f"  frames/{f.name}  {cursor}")
    return "\n".join(lines)


def _joined(words: list[Word]) -> Segment:
    return Segment(words[0].start, words[-1].end, " ".join(w.text for w in words), tuple(words))


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_rounded(v) for v in value]
    return value


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
