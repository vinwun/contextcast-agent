"""Screen capture with ffmpeg (Windows Desktop Duplication via ddagrab) and video helpers."""

import json
import logging
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# Tried in order; the first one that works on this machine is used. Constant quality
# instead of a fixed bitrate: screen content is mostly static and compresses well.
ENCODERS: tuple[tuple[str, ...], ...] = (
    ("h264_nvenc", "-preset", "p1", "-tune", "ull", "-rc", "vbr", "-cq", "33"),
    ("h264_qsv", "-preset", "veryfast", "-global_quality", "33"),
    ("h264_amf", "-usage", "lowlatency", "-rc", "cqp", "-qp_i", "32", "-qp_p", "34"),
    ("libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "30"),
)


@dataclass(frozen=True)
class Monitor:
    """A monitor as DXGI numbers it (graphics adapter, output) and where it is on the desktop."""

    adapter: int
    output: int
    left: int
    top: int
    width: int
    height: int

    def relative(self, point: tuple[int, int] | None) -> tuple[int, int] | None:
        """Desktop point in this monitor's pixels, or None if it is elsewhere."""
        if point is None:
            return None
        x, y = point[0] - self.left, point[1] - self.top
        return (x, y) if 0 <= x < self.width and 0 <= y < self.height else None


def monitor_at(monitors: list[Monitor], point: tuple[int, int] | None) -> Monitor:
    """The monitor under ``point``, else the primary one (at desktop origin), else the first."""
    for monitor in monitors:
        if monitor.relative(point) is not None:
            return monitor
    primary = next((m for m in monitors if (m.left, m.top) == (0, 0)), None)
    return primary or monitors[0]


NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
FFMPEG = ("ffmpeg", "-hide_banner", "-loglevel", "error")


def fit(max_px: int) -> str:
    """ffmpeg scale filter: longest edge at most ``max_px``, keeps aspect, never enlarges."""
    return f"scale='min({max_px},iw)':'min({max_px},ih)':force_original_aspect_ratio=decrease"


def pick_encoder() -> list[str]:
    """Encoder arguments for the first H.264 encoder that can encode a short test clip."""
    for name, *options in ENCODERS:
        test = [*FFMPEG, "-f", "lavfi", "-i", "testsrc=size=640x480:rate=30", "-t", "0.2"]
        args = ["-c:v", name, *options]
        try:
            result = subprocess.run(
                [*test, *args, "-pix_fmt", "yuv420p", "-f", "null", "-"],
                capture_output=True,
                timeout=15,
                creationflags=NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            continue
        if result.returncode == 0:
            log.info("video encoder: %s", name)
            return args
    raise RuntimeError("ffmpeg has no working H.264 encoder")


class ScreenRecorder:
    """Records one monitor to an MP4 file until stopped."""

    def __init__(
        self, path: Path, monitor: Monitor, fps: int, max_px: int, encoder: list[str]
    ) -> None:
        self.path = path
        self.log_path = path.with_suffix(".log")
        self._monitor = monitor
        self._fps = fps
        self._max_px = max_px
        self._encoder = encoder
        self._proc: subprocess.Popen[bytes] | None = None
        self._reader: threading.Thread | None = None
        self.started_at: float | None = None  # perf_counter time of the first video frame

    def start(self) -> None:
        # ddagrab can only see the outputs of the adapter its device runs on (on laptops an
        # external monitor is often wired to the other GPU), so pick that adapter explicitly.
        device = ["-init_hw_device", f"d3d11va=dda:{self._monitor.adapter}"]
        source = (
            f"ddagrab=output_idx={self._monitor.output}:framerate={self._fps}:draw_mouse=1,"
            f"hwdownload,format=bgra,{fit(self._max_px)}:force_divisible_by=2"
        )
        progress = ["-nostats", "-progress", "pipe:1", "-stats_period", "0.1"]
        graph = [*device, "-filter_hw_device", "dda", "-filter_complex", source]
        cmd = [*FFMPEG, *progress, *graph, *self._encoder]
        with self.log_path.open("wb") as log_file:
            self._proc = subprocess.Popen(
                [*cmd, "-pix_fmt", "yuv420p", "-y", str(self.path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log_file,
                creationflags=NO_WINDOW,
            )
        self._reader = threading.Thread(target=self._read_progress, daemon=True)
        self._reader.start()

    def stop(self) -> None:
        """Let ffmpeg finish the file ('q' on stdin), killing it if it hangs."""
        if self._proc is None:
            return
        try:
            assert self._proc.stdin is not None
            self._proc.stdin.write(b"q")
            self._proc.stdin.close()
        except OSError:
            pass  # ffmpeg already exited
        try:
            self._proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        if self._reader is not None:
            self._reader.join(timeout=2)
        if self._proc.returncode != 0:
            log.warning("ffmpeg exited with %s, see %s", self._proc.returncode, self.log_path)

    def _read_progress(self) -> None:
        """Estimate when the first frame was taken: now minus the video time written so far.

        Encoder delay makes each estimate a little late, so the smallest one is kept.
        """
        assert self._proc is not None and self._proc.stdout is not None
        for line in self._proc.stdout:
            key, _, value = line.strip().partition(b"=")
            if key == b"out_time_us" and value.isdigit() and int(value) > 0:
                estimate = time.perf_counter() - int(value) / 1e6
                if self.started_at is None or estimate < self.started_at:
                    self.started_at = estimate


def probe(video: Path) -> tuple[int, int, float]:
    """Width, height and duration of a video."""
    entries = "stream=width,height:format=duration"
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", entries]
    result = subprocess.run(
        [*cmd, "-of", "json", str(video)],
        capture_output=True,
        check=True,
        creationflags=NO_WINDOW,
    )
    info = json.loads(result.stdout)
    stream = info["streams"][0]
    return stream["width"], stream["height"], float(info["format"]["duration"])


def mux(video: Path, audio: Path, out: Path) -> None:
    """Combine a video and a WAV file into one MP4 without re-encoding the video."""
    inputs = ["-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a"]
    subprocess.run(
        [*FFMPEG, *inputs, "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-y", str(out)],
        check=True,
        capture_output=True,
        creationflags=NO_WINDOW,
    )
