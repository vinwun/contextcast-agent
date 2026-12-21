"""Still images from a clip's video, scaled down to a maximum edge length."""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ctxcast.recording.screen import FFMPEG, NO_WINDOW, fit


def extract(video: Path, shots: list[tuple[float, str]], out_dir: Path, max_px: int) -> list[str]:
    """Write one JPEG per (time, file name); return the names that were written."""
    out_dir.mkdir(exist_ok=True)

    def one(shot: tuple[float, str]) -> str | None:
        t, name = shot
        out = out_dir / name
        seek = ["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1"]
        subprocess.run(
            [*FFMPEG, *seek, "-vf", fit(max_px), "-q:v", "3", "-y", str(out)],
            capture_output=True,
            creationflags=NO_WINDOW,
        )
        return name if out.is_file() else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [name for name in pool.map(one, shots) if name is not None]
