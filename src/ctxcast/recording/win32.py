"""Windows APIs via ctypes: low-level keyboard hook, cursor, DPI awareness, sounds, voice.

Only import this module on Windows.
"""

import ctypes
import itertools
import os
import subprocess
import tempfile
import threading
import uuid
import winsound
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ctxcast.recording.screen import Monitor

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_QUIT = 0x12
WM_TIMER = 0x113
VK_CAPITAL = 0x14
KEYEVENTF_KEYUP = 0x2
LLKHF_INJECTED = 0x10
CURSOR_SHOWING = 0x1
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [
        ("DeviceName", wintypes.WCHAR * 32),
        ("DesktopCoordinates", wintypes.RECT),
        ("AttachedToDesktop", wintypes.BOOL),
        ("Rotation", ctypes.c_uint),
        ("Monitor", wintypes.HMONITOR),
    ]


IID_IDXGIFactory1 = GUID.from_buffer_copy(
    uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
)
_PVOID = ctypes.POINTER(ctypes.c_void_p)
dxgi = ctypes.WinDLL("dxgi")
dxgi.CreateDXGIFactory1.argtypes = [ctypes.POINTER(GUID), _PVOID]
dxgi.CreateDXGIFactory1.restype = ctypes.c_long


def _com(obj: ctypes.c_void_p, index: int, *argtypes: Any) -> Callable[..., int]:
    """Method ``index`` of a COM object's vtable, returning its HRESULT."""
    vtable = ctypes.cast(obj, ctypes.POINTER(_PVOID)).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])


def _release(obj: ctypes.c_void_p) -> None:
    vtable = ctypes.cast(obj, ctypes.POINTER(_PVOID)).contents
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(obj)


def set_dpi_aware() -> None:
    """Report cursor positions in physical pixels, matching the captured video."""
    user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)


def monitors() -> list[Monitor]:
    """Monitors attached to the desktop, numbered like ffmpeg's ddagrab (adapter, output).

    Uses DXGI, the API ddagrab itself uses, so the numbers match. Desktop coordinates are
    physical pixels.
    """
    factory = ctypes.c_void_p()
    if dxgi.CreateDXGIFactory1(ctypes.byref(IID_IDXGIFactory1), ctypes.byref(factory)) < 0:
        raise OSError("CreateDXGIFactory1 failed")
    found: list[Monitor] = []
    try:
        for a in itertools.count():
            adapter = ctypes.c_void_p()
            if _com(factory, 12, ctypes.c_uint, _PVOID)(factory, a, ctypes.byref(adapter)) < 0:
                break  # DXGI_ERROR_NOT_FOUND: no more adapters
            try:
                for o in itertools.count():
                    output = ctypes.c_void_p()
                    if (
                        _com(adapter, 7, ctypes.c_uint, _PVOID)(adapter, o, ctypes.byref(output))
                        < 0
                    ):
                        break
                    desc = DXGI_OUTPUT_DESC()
                    _com(output, 7, ctypes.POINTER(DXGI_OUTPUT_DESC))(output, ctypes.byref(desc))
                    _release(output)
                    if desc.AttachedToDesktop:
                        r = desc.DesktopCoordinates
                        found.append(
                            Monitor(a, o, r.left, r.top, r.right - r.left, r.bottom - r.top)
                        )
            finally:
                _release(adapter)
    finally:
        _release(factory)
    return found


def cursor_point() -> tuple[int, int]:
    """Desktop position of the cursor, also while it is hidden."""
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def cursor_position() -> tuple[int, int] | None:
    """Desktop position of the cursor, or None while it is hidden (e.g. in a 3D game)."""
    info = CURSORINFO(cbSize=ctypes.sizeof(CURSORINFO))
    if not user32.GetCursorInfo(ctypes.byref(info)) or not info.flags & CURSOR_SHOWING:
        return None
    return info.ptScreenPos.x, info.ptScreenPos.y


def play(wav: bytes) -> None:
    """Play WAV data without blocking (winsound cannot play memory asynchronously)."""
    if wav:
        threading.Thread(
            target=winsound.PlaySound, args=(wav, winsound.SND_MEMORY), daemon=True
        ).start()


def play_blocking(wav: bytes) -> None:
    """Play WAV data and return when it ends or another sound stops it."""
    if wav:
        winsound.PlaySound(wav, winsound.SND_MEMORY)


def stop_playing() -> None:
    winsound.PlaySound(None, 0)


SPEAK_SCRIPT = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$culture = $env:CTXCAST_LANGUAGE
$voice = $s.GetInstalledVoices() | Where-Object {
    $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $culture
} | Select-Object -First 1
if ($voice) { $s.SelectVoice($voice.VoiceInfo.Name) }
$s.SetOutputToWaveFile($env:CTXCAST_WAV)
$s.Speak($env:CTXCAST_TEXT)
$s.Dispose()
"""


def system_speech(text: str, language: str) -> bytes:
    """WAV data from the Windows voice for ``language`` (the default voice if none)."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "speech.wav"
        env = {
            **os.environ,
            "CTXCAST_TEXT": text,  # passed outside the script: no quoting problems
            "CTXCAST_LANGUAGE": language,
            "CTXCAST_WAV": str(wav),
        }
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEAK_SCRIPT],
            env=env,
            capture_output=True,
            check=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return wav.read_bytes()


class KeyHook:
    """Swallows one key system-wide and reports its press and release.

    Key repeat while held is filtered out. The callbacks run on the hook thread and must
    return quickly. Windows silently removes a hook that does not answer in time (when the
    whole computer hangs, say), and the key then does its usual thing again; so the hook
    is installed anew every few seconds, and a lost one is replaced soon. When the key is
    Caps Lock, the lock is switched off at the start, at each renewal and at the end, so
    it cannot stay on after a lost hook.
    """

    RENEW_MS = 5000

    def __init__(self, vk: int, on_down: Callable[[], None], on_up: Callable[[], None]) -> None:
        self._vk = vk
        self._on_down = on_down
        self._on_up = on_up
        self._down = False
        self._thread_id = 0
        self._ready = threading.Event()
        self._error: OSError | None = None
        self._thread = threading.Thread(target=self._run, name="ctxcast-keyhook", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._ready.wait()
        if self._error is not None:
            raise self._error

    def stop(self) -> None:
        if self._thread.is_alive():
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2)

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        callback = HOOKPROC(self._on_key)  # must stay referenced while the hook is installed
        hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, callback, kernel32.GetModuleHandleW(None), 0
        )
        if not hook:
            self._error = ctypes.WinError(ctypes.get_last_error())
            self._ready.set()
            return
        self._ready.set()
        self._caps_off()
        timer = user32.SetTimer(None, 0, self.RENEW_MS, None)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TIMER:
                # the new hook first, so no key slips through while switching
                new = user32.SetWindowsHookExW(
                    WH_KEYBOARD_LL, callback, kernel32.GetModuleHandleW(None), 0
                )
                if new:
                    user32.UnhookWindowsHookEx(hook)
                    hook = new
                self._caps_off()
        user32.KillTimer(None, timer)
        user32.UnhookWindowsHookEx(hook)
        self._caps_off()

    def _caps_off(self) -> None:
        """Switch Caps Lock off if it is the key and on (the hook lets the press through:
        it is injected)."""
        if self._vk == VK_CAPITAL and user32.GetKeyState(VK_CAPITAL) & 1:
            user32.keybd_event(VK_CAPITAL, 0x3A, 0, 0)
            user32.keybd_event(VK_CAPITAL, 0x3A, KEYEVENTF_KEYUP, 0)

    def _on_key(self, code: int, wparam: int, lparam: int) -> int:
        if code == 0:
            info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if info.vkCode == self._vk and not info.flags & LLKHF_INJECTED:
                if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN) and not self._down:
                    self._down = True
                    self._on_down()
                elif wparam in (WM_KEYUP, WM_SYSKEYUP):
                    self._down = False
                    self._on_up()
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)
