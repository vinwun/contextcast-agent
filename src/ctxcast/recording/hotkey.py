"""The global push-to-talk key.

Hold mode: pressing starts, releasing stops. Toggle mode: each press starts or stops.
The key is swallowed system-wide while ctxcast runs (Caps Lock does not toggle).
"""

import sys
from collections.abc import Callable
from typing import Literal

KEYS: dict[str, int] = {
    "caps_lock": 0x14,
    "scroll_lock": 0x91,
    "pause": 0x13,
    "insert": 0x2D,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}


def key_code(name: str) -> int:
    """Virtual-key code for a name from KEYS or a raw code like ``vk:0x14``."""
    name = name.strip().lower()
    if name in KEYS:
        return KEYS[name]
    if name.startswith("vk:"):
        return int(name[3:], 0)
    raise ValueError(f"unknown hotkey '{name}', use one of {', '.join(KEYS)} or vk:<code>")


def usage(name: str, mode: str) -> str:
    """How to record, for messages: "hold Caps Lock and talk" or the toggle variant."""
    name = name.strip().lower()
    key = name if name.startswith("vk:") else name.replace("_", " ").title()
    if mode == "toggle":
        return f"press {key} to start talking and press it again to stop"
    return f"hold {key} and talk"


class Hotkey:
    def __init__(
        self,
        name: str,
        mode: Literal["hold", "toggle"],
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
    ) -> None:
        self._vk = key_code(name)
        self._mode = mode
        self._on_start = on_start
        self._on_stop = on_stop
        self._active = False
        self._hook = None

    def start(self) -> None:
        if sys.platform != "win32":
            raise NotImplementedError("the global hotkey only works on Windows so far")
        from ctxcast.recording.win32 import KeyHook

        self._hook = KeyHook(self._vk, self.press, self.release)
        self._hook.start()

    def stop(self) -> None:
        if self._hook is not None:
            self._hook.stop()

    def press(self) -> None:
        if self._mode == "hold" or not self._active:
            self._active = True
            self._on_start()
        else:
            self._active = False
            self._on_stop()

    def release(self) -> None:
        if self._mode == "hold" and self._active:
            self._active = False
            self._on_stop()
