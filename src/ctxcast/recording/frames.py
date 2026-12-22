"""Still images from a clip's video: the prepared frames, and more on request."""

import json
import math
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ctxcast.recording import clip
from ctxcast.recording.screen import FFMPEG, NO_WINDOW, fit

MAX_EXTRA = 100  # images per request: each one costs context when Claude reads it
MAX_SHEET = 36  # cells per overview sheet; more would make them too small to see much
SHEET_GAP = 4  # pixels between the cells of a sheet


def extract(
    video: Path,
    shots: list[tuple[float, str]],
    out_dir: Path,
    vf: str | Callable[[float], str],
) -> list[str]:
    """Write one JPEG per (time, file name); return the names written.

    ``vf`` is the ffmpeg filter chain, or a function giving it for a time.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    def one(shot: tuple[float, str]) -> str | None:
        t, name = shot
        out = out_dir / name
        seek = ["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1"]
        chain = vf(t) if callable(vf) else vf
        subprocess.run(
            [*FFMPEG, *seek, "-vf", chain, "-q:v", "3", "-y", str(out)],
            capture_output=True,
            creationflags=NO_WINDOW,
        )
        return name if out.is_file() else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [name for name in pool.map(one, shots) if name is not None]


def prepared(video: Path, shots: list[tuple[float, str]], out_dir: Path, max_px: int) -> list[str]:
    """The frames that come with a clip's message."""
    return extract(video, shots, out_dir, fit(max_px))


@dataclass(frozen=True)
class Region:
    """A rectangle in the pixels of the clip's prepared frames (what Claude has seen)."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Image:
    path: str  # relative to the clip folder
    width: int
    height: int
    scale: float  # image pixels per prepared-frame pixel
    cursor: clip.Point | None  # in prepared-frame pixels
    times: tuple[float, ...]  # one per image, or the cells of a sheet (row by row)
    reduced: bool  # made smaller than asked, to fit max_px
    columns: int = 1


def range_times(start: float, end: float, fps: float) -> list[float]:
    count = int((end - start) * fps + 1e-9) + 1
    return [round(start + i / fps, 2) for i in range(count)]


def more(
    folder: Path,
    times: list[float],
    max_px: int,
    region: Region | None = None,
    scale: float | None = None,
    sheet: bool = False,
    columns: int | None = None,
) -> list[Image]:
    """Extra frames, crops or one overview sheet of a finished clip, in ``frames/more/``.

    With ``scale`` an image has that many pixels per prepared-frame pixel; without, see
    ``Geometry.output_size``. Either way it is at most ``max_px`` large.
    """
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    duration = meta["duration"]
    times = sorted({round(min(max(t, 0.0), max(duration - 0.05, 0.0)), 2) for t in times})
    limit = MAX_SHEET if sheet else MAX_EXTRA
    if len(times) > limit:
        what = "cells in a sheet" if sheet else "images at once"
        raise ValueError(f"{len(times)} times given, at most {limit} {what}")

    geometry = Geometry.of(meta, region)
    suffix = "" if region is None else f"_crop{geometry.region.x}-{geometry.region.y}-"
    suffix += "" if region is None else f"{geometry.region.width}x{geometry.region.height}"
    out_dir = folder / "frames" / "more"
    video = folder / "clip.mp4"
    track = [(t, None if x is None else (x, y)) for t, x, y in meta["cursor"]]

    def cursor(t: float) -> clip.Point | None:
        return clip.scale_point(clip.cursor_at(track, t), meta["frame_scale"])

    if sheet:
        return [_sheet(video, times, out_dir, geometry, max_px, scale, columns, suffix)]

    width, height, reduced = geometry.output_size(max_px, scale)
    shots = [(t, f"{t:05.2f}{suffix}.jpg") for t in times]
    written = set(extract(video, shots, out_dir, geometry.filter(width, height)))
    return [
        Image(
            f"frames/more/{name}",
            width,
            height,
            round(width / geometry.region.width, 2),
            cursor(t),
            (t,),
            reduced,
        )
        for t, name in shots
        if name in written
    ]


@dataclass(frozen=True)
class Geometry:
    """A region of the prepared frames and the matching part of the video."""

    region: Region  # prepared-frame pixels, clamped to the frame
    video_crop: tuple[int, int, int, int] | None  # x, y, w, h in video pixels; None = all
    video_size: tuple[int, int]  # size of that part in video pixels

    @staticmethod
    def of(meta: dict, region: Region | None) -> "Geometry":
        video_w, video_h = meta["video"]["width"], meta["video"]["height"]
        # frame pixels = screen pixels * frame_scale; video pixels = screen pixels * video/monitor
        to_video = video_w / meta["monitor"]["width"] / meta["frame_scale"]
        frame_w, frame_h = round(video_w / to_video), round(video_h / to_video)
        if region is None:
            return Geometry(Region(0, 0, frame_w, frame_h), None, (video_w, video_h))
        x = min(max(region.x, 0), frame_w - 1)
        y = min(max(region.y, 0), frame_h - 1)
        width = max(1, min(region.width, frame_w - x))
        height = max(1, min(region.height, frame_h - y))
        vx, vy = round(x * to_video), round(y * to_video)
        vw = max(2, min(round(width * to_video), video_w - vx))
        vh = max(2, min(round(height * to_video), video_h - vy))
        return Geometry(Region(x, y, width, height), (vx, vy, vw, vh), (vw, vh))

    def output_size(self, max_px: int, scale: float | None) -> tuple[int, int, bool]:
        """Width, height and whether max_px made it smaller than asked.

        Without ``scale``, whole frames match the prepared ones and crops keep the video's
        own resolution.
        """
        if scale is None and self.video_crop is None:
            scale = 1.0
        if scale is None:
            width, height = self.video_size
        else:
            width, height = self.region.width * scale, self.region.height * scale
        shrink = min(1.0, max_px / max(width, height))
        return max(1, round(width * shrink)), max(1, round(height * shrink)), shrink < 1

    def filter(self, width: int, height: int, label: str | None = None) -> str:
        steps = []
        if self.video_crop is not None:
            x, y, w, h = self.video_crop
            steps.append(f"crop={w}:{h}:{x}:{y}")
        steps.append(f"scale={width}:{height}:flags=lanczos")
        if label is not None:
            size = max(10, height // 9)
            steps.append(
                f"drawtext=text='{label}':x=3:y=3:fontsize={size}:fontcolor=white"
                ":box=1:boxcolor=black@0.6:boxborderw=2"
            )
        return ",".join(steps)


def _sheet(
    video: Path,
    times: list[float],
    out_dir: Path,
    geometry: Geometry,
    max_px: int,
    scale: float | None,
    columns: int | None,
    suffix: str,
) -> Image:
    """Many moments in one image, each cell labelled with its time: cheap to look at."""
    n = len(times)
    columns = min(columns or math.ceil(math.sqrt(n)), n)
    rows = math.ceil(n / columns)
    # the whole sheet fits into max_px; a cell is never larger than the source
    cell_w, cell_h, reduced = geometry.output_size(max_px, scale)
    shrink = min(
        1.0,
        (max_px - SHEET_GAP * (columns - 1)) / (cell_w * columns),
        (max_px - SHEET_GAP * (rows - 1)) / (cell_h * rows),
    )
    cell_w, cell_h = max(2, round(cell_w * shrink)), max(2, round(cell_h * shrink))

    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"sheet_{times[0]:05.2f}-{times[-1]:05.2f}_{n}{suffix}.jpg"
    with tempfile.TemporaryDirectory() as tmp:
        cells = Path(tmp)
        shots = [(t, f"{i:03d}.jpg") for i, t in enumerate(times)]
        written = extract(
            video, shots, cells, lambda t: geometry.filter(cell_w, cell_h, f"{t:.2f} s")
        )
        if len(written) != n:  # this ffmpeg may lack drawtext: cells without labels
            written = extract(video, shots, cells, geometry.filter(cell_w, cell_h))
        if len(written) != n:
            raise OSError("could not extract the frames for the sheet")
        tile = ["-vf", f"tile={columns}x{rows}:padding={SHEET_GAP}:color=white"]
        output = ["-frames:v", "1", "-q:v", "3", "-y", str(out_dir / name)]
        subprocess.run(
            [*FFMPEG, "-i", str(cells / "%03d.jpg"), *tile, *output],
            capture_output=True,
            creationflags=NO_WINDOW,
            check=True,
        )
    width = columns * cell_w + SHEET_GAP * (columns - 1)
    height = rows * cell_h + SHEET_GAP * (rows - 1)
    return Image(
        f"frames/more/{name}",
        width,
        height,
        round(cell_w / geometry.region.width, 2),
        None,
        tuple(times),
        reduced or shrink < 1,
        columns,
    )
