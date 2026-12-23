import json
from datetime import datetime
from pathlib import Path

from ctxcast.recording.clip import (
    Frame,
    Segment,
    Word,
    build_message,
    cursor_at,
    ensure_data_dir,
    frame_name,
    frame_scale,
    frame_times,
    new_clip_dir,
    scale_point,
    shift,
    split_sentences,
    write_transcript,
)


def sentence(start: float, end: float, text: str = "Satz.") -> Segment:
    return Segment(start, end, text, (Word(start, end, text),))


def test_frame_times_start_middles_end() -> None:
    times = frame_times(10.0, [sentence(1.0, 3.0), sentence(4.0, 8.0)])
    assert times == [0.0, 2.0, 6.0, 9.9]


def test_frame_times_drops_close_times_and_clamps_early_speech() -> None:
    # speech that began before the first video frame has negative times
    times = frame_times(2.0, [sentence(-0.6, 0.4), sentence(1.5, 1.9)])
    assert times == [0.0, 1.7]


def test_frame_times_fill_long_gaps() -> None:
    times = frame_times(20.0, [sentence(0.0, 20.0)])
    assert times == [0.0, 5.0, 10.0, 14.9, 19.9]


def test_split_sentences_at_sentence_ends_and_long_clauses() -> None:
    words = (
        Word(0.0, 0.5, "Hier"),
        Word(0.5, 1.0, "oben."),
        Word(1.2, 2.0, "Und"),
        Word(2.0, 6.0, "dann,"),  # clause of 4.8 s: split at the comma
        Word(6.0, 6.5, "kurz,"),  # short clause: keep going
        Word(6.5, 7.0, "fertig"),
    )
    parts = split_sentences([Segment(0.0, 7.0, "...", words)])
    assert [p.text for p in parts] == ["Hier oben.", "Und dann,", "kurz, fertig"]
    assert [(p.start, p.end) for p in parts] == [(0.0, 1.0), (1.2, 6.0), (6.0, 7.0)]


def test_frame_name_sorts_by_time() -> None:
    assert [frame_name(t) for t in (0.0, 2.15, 12.4)] == ["00.0.jpg", "02.1.jpg", "12.4.jpg"]


def test_shift_moves_words_too() -> None:
    moved = shift([sentence(1.0, 2.0)], -0.5)[0]
    assert (moved.start, moved.end) == (0.5, 1.5)
    assert (moved.words[0].start, moved.words[0].end) == (0.5, 1.5)


def test_cursor_at_picks_nearest_sample() -> None:
    samples = [(0.0, (1, 1)), (1.0, None), (2.0, (5, 5))]
    assert cursor_at(samples, 0.4) == (1, 1)
    assert cursor_at(samples, 0.9) is None
    assert cursor_at(samples, 9.0) == (5, 5)
    assert cursor_at([], 1.0) is None


def test_frame_scale_from_screen_pixels() -> None:
    # 2560x1600 screen, video scaled to 1920x1200, frames at most 1280 px
    assert frame_scale((2560, 1600), (1920, 1200), 1280) == 0.5
    # small video: the frame cannot be larger than the video
    assert frame_scale((2560, 1600), (960, 600), 1280) == 0.375
    # never enlarges
    assert frame_scale((800, 600), (800, 600), 1280) == 1.0


def test_scale_point() -> None:
    assert scale_point((2210, 141), 0.5) == (1105, 70)
    assert scale_point(None, 0.5) is None


def test_build_message() -> None:
    folder = Path("clips") / "2026-12-21_20-15-03"
    message = build_message(
        folder,
        12.4,
        [sentence(2.1, 4.66, "Der Sprung ist zu hoch.")],
        [Frame(0.0, "00.0.jpg", None), Frame(3.4, "03.4.jpg", (1105, 70))],
    )
    assert message == "\n".join(
        [
            "[ctxcast clip 2026-12-21_20-15-03, 12.4 s]",
            f"folder: {folder}",
            "transcript:",
            "    2.1-  4.7  Der Sprung ist zu hoch.",
            "frames:",
            "  frames/00.0.jpg  cursor hidden",
            "  frames/03.4.jpg  cursor 1105,70",
        ]
    )


def test_write_transcript_keeps_words(tmp_path: Path) -> None:
    write_transcript(tmp_path, [sentence(2.104, 4.666, "Hallo.")], "de")
    data = json.loads((tmp_path / "transcript.json").read_text(encoding="utf-8"))
    assert data["language"] == "de"
    assert data["segments"][0]["start"] == 2.1
    assert data["segments"][0]["words"] == [[2.1, 4.67, "Hallo."]]


def test_write_transcript_has_one_line_per_sentence(tmp_path: Path) -> None:
    write_transcript(tmp_path, [sentence(0.0, 1.0, "Eins."), sentence(1.0, 2.0, "Zwei.")], "de")
    lines = (tmp_path / "transcript.json").read_text(encoding="utf-8").splitlines()
    assert sum('"text"' in line for line in lines) == 2
    assert len(lines) == 7


def test_data_dir_ignores_itself(tmp_path: Path) -> None:
    ensure_data_dir(tmp_path / ".ctxcast")
    assert (tmp_path / ".ctxcast" / ".gitignore").read_text(encoding="utf-8") == "*\n"


def test_new_clip_dir_avoids_collisions(tmp_path: Path) -> None:
    now = datetime(2026, 12, 21, 20, 15, 3)
    first = new_clip_dir(tmp_path, now)
    second = new_clip_dir(tmp_path, now)
    assert first.name == "2026-12-21_20-15-03"
    assert second.name == "2026-12-21_20-15-03-2"
