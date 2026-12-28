from ctxcast.recording.transcribe import spoken


def test_made_up_text_at_the_end_of_a_clip_is_dropped() -> None:
    assert spoken(270.31, 272.47, "Ja, aber das sind jetzt ja auch mehrere Aufträge.")
    assert spoken(26.14, 26.14, "Okay.")  # a real word with a bad timestamp
    assert not spoken(79.26, 79.30, "Vielen Dank.")
    assert not spoken(274.95, 275.11, "wo man haltet, " * 14)
