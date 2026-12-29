import os
import subprocess
import sys
import time

import pytest

from ctxcast.recording.hotkey import Hotkey, parse, usage


def test_parse_keys_mouse_buttons_and_raw_codes() -> None:
    assert parse("caps_lock") == ("key", 0x14)
    assert parse(" F8 ") == ("key", 0x77)
    assert parse("vk:0x91") == ("key", 0x91)
    assert parse("mouse_back") == ("mouse", 1)
    assert parse("Mouse_Forward") == ("mouse", 2)


def test_parse_rejects_unknown_names() -> None:
    with pytest.raises(ValueError, match="unknown hotkey"):
        parse("a")


def recorder(mode: str) -> tuple[Hotkey, list[str]]:
    events: list[str] = []
    hotkey = Hotkey(
        "caps_lock", mode, lambda: events.append("start"), lambda: events.append("stop")
    )
    return hotkey, events


def test_hold_mode_starts_on_press_and_stops_on_release() -> None:
    hotkey, events = recorder("hold")
    hotkey.press()
    hotkey.release()
    hotkey.release()  # a stray release does nothing
    assert events == ["start", "stop"]


def test_toggle_mode_flips_on_each_press() -> None:
    hotkey, events = recorder("toggle")
    hotkey.read([b"d\n", b"u\n", b"d\n", b"u\n"])  # as the helper process reports them
    assert events == ["start", "stop"]


def test_usage_names_the_key_and_mode() -> None:
    assert usage("caps_lock", "hold") == "hold Caps Lock and talk"
    assert usage("F8", "toggle") == "press F8 to start talking and press it again to stop"
    assert usage("vk:0x41", "hold") == "hold vk:0x41 and talk"
    assert usage("mouse_back", "hold") == "hold the mouse's back button and talk"


@pytest.mark.skipif(
    sys.platform != "win32" or bool(os.environ.get("CI")), reason="needs a Windows desktop"
)
def test_helper_process_reports_and_swallows_the_key() -> None:
    from ctxcast.recording import win32

    f24 = 0x87  # no program uses it
    helper = subprocess.Popen(
        [sys.executable, "-m", "ctxcast.recording.hookproc", "key", str(f24)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert helper.stdout is not None and helper.stdin is not None
    try:
        assert helper.stdout.readline() == b"ready\n"
        win32.user32.keybd_event(f24, 0, 0, 0)
        win32.user32.keybd_event(f24, 0, win32.KEYEVENTF_KEYUP, 0)
        assert helper.stdout.readline() == b"d\n"
        assert helper.stdout.readline() == b"u\n"
        helper.stdin.close()
        start = time.monotonic()
        assert helper.wait(timeout=5) == 0 and time.monotonic() - start < 3
    finally:
        helper.kill()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_side_button_held_through_clicks_of_a_mouse_that_reports_it_released() -> None:
    from ctxcast.recording import win32

    events: list[str] = []
    hook = win32.InputHook("mouse", 1, lambda: events.append("d"), lambda: events.append("u"))
    x_down, x_up, left_down, left_up, right_down = 0x20B, 0x20C, 0x201, 0x202, 0x204
    # as such a mouse reports it: each click "releases" the side button until it ends
    for message, at in [
        (x_down, 2127),
        (left_down, 3087),
        (x_up, 3088),
        (left_up, 3183),
        (x_down, 3183),
        (right_down, 4447),
        (left_down, 4863),
        (x_up, 4864),
        (left_up, 4967),
        (x_down, 4968),
    ]:
        assert hook.on_mouse(message, 1 if message in (x_down, x_up) else 0, at) == (
            message in (x_down, x_up)
        )
    assert events == ["d"]
    hook.on_mouse(x_up, 1, 5911)  # a real release, long after the click
    assert events == ["d", "u"]

    hook.on_mouse(x_down, 1, 6327)
    hook.on_mouse(left_down, 0, 6607)
    hook.on_mouse(x_up, 1, 6608)
    hook.on_mouse(left_up, 0, 6695)  # no press comes back: let go during the click
    hook.waited()
    assert events == ["d", "u", "d", "u"]
    hook.on_mouse(x_up, 2, 7000)  # the other side button is not ours
    assert events == ["d", "u", "d", "u"]
