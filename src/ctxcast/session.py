"""The one running recorder: which process it is and which Claude Code session it serves.

Only one recorder can own the hotkey. Its process id is kept in a small state file; a new
recorder writes its own id there, and the old one notices and quits. ``ctxcast stop``
removes the file. A recorder started from a Claude Code session also quits when that
session's process is gone.
"""

import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

STATE_DIR = Path.home() / ".claude" / "ctxcast"
STATE_FILE = STATE_DIR / "recorder.json"
LOG_FILE = STATE_DIR / "recorder.log"


@dataclass(frozen=True)
class State:
    pid: int
    project: str
    session: str | None = None  # Claude Code session id, if started from one
    claude_pid: int | None = None  # its claude process
    usage: str = ""  # how to record, e.g. "hold Caps Lock and talk"
    ready: bool = False  # the speech model is loaded and the hotkey is active


def read(path: Path = STATE_FILE) -> State | None:
    try:
        return State(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def write(state: State, path: Path = STATE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state)), encoding="utf-8")
    tmp.replace(path)  # atomic: readers never see half a file


def running(path: Path = STATE_FILE) -> State | None:
    """The recorder in the state file, if its process still exists."""
    state = read(path)
    return state if state is not None and process_alive(state.pid) else None


class Lease:
    """This process's claim on the hotkey; ``lost()`` says why it has to stop, if it has."""

    def __init__(self, project: Path, usage: str, path: Path = STATE_FILE) -> None:
        claude_pid = os.environ.get("CLAUDE_PID")
        self._path = path
        self.state = State(
            pid=os.getpid(),
            project=str(project),
            session=os.environ.get("CLAUDE_CODE_SESSION_ID"),
            claude_pid=int(claude_pid) if claude_pid and claude_pid.isdigit() else None,
            usage=usage,
        )
        write(self.state, path)

    def ready(self) -> None:
        self.state = State(**{**asdict(self.state), "ready": True})
        if not self.lost():
            write(self.state, self._path)

    def lost(self) -> str | None:
        current = read(self._path)
        if current is None:
            return "stopped"
        if current.pid != self.state.pid:
            return "another recorder took over the hotkey"
        if self.state.claude_pid is not None and not process_alive(self.state.claude_pid):
            return "the Claude Code session has ended"
        return None

    def release(self) -> None:
        current = read(self._path)
        if current is not None and current.pid == self.state.pid:
            self._path.unlink(missing_ok=True)


def stop(path: Path = STATE_FILE, timeout: float = 60.0) -> State | None:
    """Ask the running recorder to quit and wait until it has (clips in progress finish)."""
    state = running(path)
    path.unlink(missing_ok=True)
    if state is None:
        return None
    deadline = time.monotonic() + timeout
    while process_alive(state.pid) and time.monotonic() < deadline:
        time.sleep(0.2)
    return state


def process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102  # timeout
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
