import pytest

from ctxcast.recording.hotkey import Hotkey, key_code, usage


def test_key_code_names_and_raw_codes() -> None:
    assert key_code("caps_lock") == 0x14
    assert key_code(" F8 ") == 0x77
    assert key_code("vk:0x91") == 0x91


def test_key_code_rejects_unknown_names() -> None:
    with pytest.raises(ValueError, match="unknown hotkey"):
        key_code("a")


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
    hotkey.press()
    hotkey.release()
    hotkey.press()
    hotkey.release()
    assert events == ["start", "stop"]


def test_usage_names_the_key_and_mode() -> None:
    assert usage("caps_lock", "hold") == "hold Caps Lock and talk"
    assert usage("F8", "toggle") == "press F8 to start talking and press it again to stop"
    assert usage("vk:0x41", "hold") == "hold vk:0x41 and talk"
