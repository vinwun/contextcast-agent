"""The hotkey's helper process: runs only the system-wide hook and reports the key.

Windows passes every key press (and with a mouse hook every mouse move) through the hook
before any program sees it, so the hook must answer at once. In the recorder's process it
would often wait for Python, busy with a clip, and the mouse would lag in every program.
Here nothing else runs. Started by ``Hotkey`` as ``python -m ctxcast.recording.hookproc
<key|mouse> <code>``; prints "ready", then "d" and "u" for each press and release, and
quits when its input closes (also when the recorder is gone).
"""

import os
import sys


def main(argv: list[str]) -> int:
    from ctxcast.recording import win32

    kind, code = argv[0], int(argv[1], 0)
    win32.kernel32.SetPriorityClass(win32.kernel32.GetCurrentProcess(), 0x8000)  # above normal
    hook = win32.InputHook(kind, code, lambda: os.write(1, b"d\n"), lambda: os.write(1, b"u\n"))
    try:
        hook.start()
    except OSError as exc:
        os.write(1, f"error: {exc}\n".encode())
        return 1
    os.write(1, b"ready\n")
    sys.stdin.buffer.read()  # until the recorder closes it, or ends
    hook.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
