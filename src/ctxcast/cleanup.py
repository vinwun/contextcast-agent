"""Deleting old clips, in every project ctxcast has recorded in, not only the current one:
a project that is finished and never started again is cleaned up the next time ctxcast
runs anywhere. Those projects are listed in ``projects.txt``; each keeps its clips as long
as its own ``keep_clips_days`` says. ``uninstall`` removes what ctxcast left on the
computer."""

import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ctxcast.config import Config, ConfigError, load_config
from ctxcast.install import PLUGIN_DIR, is_plugin

PROJECTS_FILE = Path.home() / ".claude" / "ctxcast" / "projects.txt"
STAMP = "%Y-%m-%d_%H-%M-%S"  # the start of each clip folder's name
SPARE = timedelta(hours=1)  # newer clips stay while a recorder runs: one may be in the works


@dataclass(frozen=True)
class Cleaned:
    clips: int
    size: int  # bytes
    projects: int  # projects that had clips deleted

    def __str__(self) -> str:
        if not self.clips:
            return "No clips to delete."
        clips = f"{self.clips} clip{'s' if self.clips != 1 else ''}"
        where = f"{self.projects} project{'s' if self.projects != 1 else ''}"
        return f"Deleted {clips} ({self.size / 1e6:.0f} MB) in {where}."


def remember(project: Path, file: Path = PROJECTS_FILE) -> None:
    """Add a project to the list."""
    projects = _read(file)
    path = str(project.resolve())
    if path not in projects:
        _write(file, [*projects, path])


def clean(
    days: int | None = None,
    now: datetime | None = None,
    file: Path = PROJECTS_FILE,
    spare: timedelta = SPARE,
) -> Cleaned:
    """Delete old clips in every listed project: older than each project's
    ``keep_clips_days`` (0 there: none), or older than ``days`` in all of them (0: all).
    Clips newer than ``spare`` always stay. Projects whose folder is gone are taken off
    the list."""
    now = now or datetime.now()
    clips = size = projects = 0
    kept = []
    for project in map(Path, _read(file)):
        if not project.is_dir():
            continue
        kept.append(str(project))
        try:
            config = load_config(project)
        except (ConfigError, OSError):
            continue  # its settings are broken: better keep its clips
        limit = config.keep_clips_days if days is None else days
        folder = project / config.data_dir / "clips"
        if (days is None and not limit) or not folder.is_dir():
            continue
        cutoff = min(now - timedelta(days=limit), now - spare)
        deleted = 0
        for clip in folder.iterdir():
            made = clip_time(clip.name)
            if made is None or made >= cutoff or not clip.is_dir():
                continue
            bytes_ = _size(clip)
            shutil.rmtree(clip, ignore_errors=True)  # a file may be open somewhere
            if not clip.exists():
                deleted += 1
                size += bytes_
        clips += deleted
        projects += deleted > 0
    if len(kept) != len(_read(file)):
        _write(file, kept)
    return Cleaned(clips, size, projects)


def uninstall(
    data: bool = False, file: Path = PROJECTS_FILE, plugin: Path = PLUGIN_DIR
) -> list[str]:
    """Delete the clips in every listed project, the plugin and ctxcast's own folder (the
    folder of ``file``: settings, log, project list); with ``data`` also the data folders
    of the listed projects, else name them. Run it with no recorder running. Returns what
    happened, one line each."""
    folders = []  # before the settings that may name the data folder are gone
    for project in map(Path, _read(file)):
        try:
            config = load_config(project)
        except (ConfigError, OSError):
            config = Config()
        folder = project / config.data_dir
        if folder.is_dir() and _ours(project, folder):
            folders.append(folder)
    lines = [str(clean(0, file=file, spare=timedelta(0)))]
    if data:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
            lines.append(f"{'Kept (in use?)' if folder.exists() else 'Deleted'} {folder}")
    elif folders:
        lines.append("Data folders left (status list, item notes; --data deletes them):")
        lines += [f"  {folder}" for folder in folders]
    for folder, what in ((plugin, "the Claude Code plugin"), (file.parent, "ctxcast's settings")):
        if not folder.exists():
            continue
        if folder == plugin and not is_plugin(folder):
            lines.append(f"Kept {folder}: it is not the ctxcast plugin")
            continue
        shutil.rmtree(folder, ignore_errors=True)
        lines.append(f"{'Could not delete' if folder.exists() else 'Deleted'} {what}: {folder}")
    return lines


def _ours(project: Path, folder: Path) -> bool:
    """A data folder ctxcast made inside the project: never the project itself, or a folder
    elsewhere that ``data_dir`` might name."""
    project, folder = project.resolve(), folder.resolve()
    ignore = folder / ".gitignore"
    return (
        project in folder.parents
        and ignore.is_file()
        and ignore.read_text(encoding="utf-8").strip() == "*"
    )


def clip_time(name: str) -> datetime | None:
    """When a clip folder was made, from its name ("2026-12-24_11-52-15", maybe "-2")."""
    try:
        return datetime.strptime(name[:19], STAMP)
    except ValueError:
        return None


def _size(folder: Path) -> int:
    return sum(
        os.path.getsize(os.path.join(root, name))
        for root, _, names in os.walk(folder)
        for name in names
    )


def _read(file: Path) -> list[str]:
    try:
        return [line for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return []


def _write(file: Path, folders: list[str]) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_name(f"{file.name}.{os.getpid()}.tmp")
    tmp.write_text("".join(f"{f}\n" for f in folders), encoding="utf-8")
    tmp.replace(file)
