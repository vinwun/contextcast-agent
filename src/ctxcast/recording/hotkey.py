"""The global push-to-talk key: a key, or a mouse side button.

Hold mode: pressing starts, releasing stops. Toggle mode: each press starts or stops.
The key is swallowed system-wide while ctxcast runs (Caps Lock does not toggle, the back
button does not go back). The hook runs in a helper process of its own (``hookproc``).
"""

import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from typing import Literal

log = logging.getLogger(__name__)

KEYS: dict[str, int] = {
    "caps_lock": 0x14,
    "scroll_lock": 0x91,
    "pause": 0x13,
    "insert": 0x2D,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}
MOUSE: dict[str, int] = {"mouse_back": 1, "mouse_forward": 2}  # the side buttons
SPOKEN = {"mouse_back": "the mouse's back button", "mouse_forward": "the mouse's forward button"}


def parse(name: str) -> tuple[Literal["key", "mouse"], int]:
    """("key", virtual-key code) or ("mouse", side button) for a name from KEYS or MOUSE,
    or a raw key code like ``vk:0x14``."""
    name = name.strip().lower()
    if name in KEYS:
        return "key", KEYS[name]
    if name in MOUSE:
        return "mouse", MOUSE[name]
    if name.startswith("vk:"):
        return "key", int(name[3:], 0)
    names = ", ".join([*KEYS, *MOUSE])
    raise ValueError(f"unknown hotkey '{name}', use one of {names} or vk:<code>")


def usage(name: str, mode: str) -> str:
    """How to record, for messages: "hold Caps Lock and talk" or the toggle variant."""
    name = name.strip().lower()
    key = SPOKEN.get(name) or (name if name.startswith("vk:") else name.replace("_", " ").title())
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
        self._kind, self._code = parse(name)
        self._mode = mode
        self._on_start = on_start
        self._on_stop = on_stop
        self._active = False
        self._process: subprocess.Popen[bytes] | None = None
        self._stopping = False

    def start(self) -> None:
        if sys.platform != "win32":
            raise NotImplementedError("the global hotkey only works on Windows so far")
        self._spawn()
        threading.Thread(target=self._watch, name="ctxcast-hotkey", daemon=True).start()

    def stop(self) -> None:
        self._stopping = True
        process = self._process
        if process is not None and process.stdin is not None:
            process.stdin.close()  # the helper quits when its input closes
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()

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

    def read(self, lines: Iterable[bytes]) -> None:
        """Act on the helper's reports until its output ends."""
        for line in lines:
            if line.strip() == b"d":
                self.press()
            elif line.strip() == b"u":
                self.release()

    def _spawn(self) -> None:
        cmd = [sys.executable, "-m", "ctxcast.recording.hookproc", self._kind, str(self._code)]
        process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert process.stdout is not None
        answer = process.stdout.readline().decode(errors="replace").strip()
        if answer != "ready":
            process.kill()
            raise OSError(f"the hotkey could not be set up: {answer or 'no answer'}")
        self._process = process

    def _watch(self) -> None:
        """Read the helper's reports; start it again if it ends on its own."""
        while True:
            process = self._process
            assert process is not None and process.stdout is not None
            self.read(process.stdout)
            if self._stopping:
                return
            log.warning("the hotkey's helper process ended (%s), starting it again", process.wait())
            self.release()  # a press it saw may have no release
            time.sleep(1)
            try:
                self._spawn()
            except OSError as exc:
                log.error("%s; the hotkey does not work until ctxcast is restarted", exc)
                return
