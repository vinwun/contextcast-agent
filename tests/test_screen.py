from ctxcast.recording.screen import Monitor, monitor_at

LAPTOP = Monitor(adapter=0, output=0, left=0, top=0, width=2560, height=1600)
# external monitor left of the laptop, wired to the second GPU
EXTERNAL = Monitor(adapter=1, output=0, left=-1920, top=200, width=1920, height=1080)


def test_relative_point_on_and_off_the_monitor() -> None:
    assert EXTERNAL.relative((-1900, 210)) == (20, 10)
    assert EXTERNAL.relative((10, 10)) is None
    assert EXTERNAL.relative(None) is None


def test_monitor_at_picks_the_one_under_the_cursor() -> None:
    assert monitor_at([LAPTOP, EXTERNAL], (-5, 500)) == EXTERNAL
    assert monitor_at([LAPTOP, EXTERNAL], (5, 500)) == LAPTOP


def test_monitor_at_falls_back_to_the_primary() -> None:
    assert monitor_at([EXTERNAL, LAPTOP], (99999, 0)) == LAPTOP
    assert monitor_at([EXTERNAL], (99999, 0)) == EXTERNAL
