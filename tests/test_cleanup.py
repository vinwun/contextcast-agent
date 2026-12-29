from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ctxcast import cleanup
from ctxcast.cleanup import clean, remember
from ctxcast.config import Config, load_config

NOW = datetime(2026, 12, 28, 12, 0, 0)


@pytest.fixture(autouse=True)
def no_global_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cleanup, "load_config", lambda p: load_config(p, tmp_path / "none"))


def project(folder: Path, *names: str, keep_days: int | None = None) -> Path:
    """A project with clips of these names, and its own keep_clips_days if given."""
    for name in names:
        (folder / ".ctxcast" / "clips" / name).mkdir(parents=True)
        (folder / ".ctxcast" / "clips" / name / "clip.mp4").write_bytes(b"x" * 1000)
    if keep_days is not None:
        (folder / ".ctxcast" / "config.toml").write_text(f"keep_clips_days = {keep_days}\n")
    return folder


def clip_names(folder: Path) -> list[str]:
    return sorted(p.name for p in (folder / ".ctxcast" / "clips").iterdir())


def test_each_project_keeps_its_clips_as_long_as_it_says(tmp_path: Path) -> None:
    listed = tmp_path / "projects.txt"
    a = project(tmp_path / "a", "2026-11-20_10-00-00", "2026-12-20_10-00-00", "notes")
    b = project(tmp_path / "b", "2026-12-20_10-00-00-2", keep_days=3)
    c = project(tmp_path / "c", "2025-01-01_10-00-00", keep_days=0)  # keeps them all
    for folder in (a, b, a, c, tmp_path / "gone"):
        remember(folder, listed)
    assert len(listed.read_text().splitlines()) == 4  # each project once

    cleaned = clean(now=NOW, file=listed)
    assert (cleaned.clips, cleaned.size, cleaned.projects) == (2, 2000, 2)
    assert clip_names(a) == ["2026-12-20_10-00-00", "notes"]
    assert clip_names(b) == []
    assert clip_names(c) == ["2025-01-01_10-00-00"]
    assert "gone" not in listed.read_text()  # a project folder that no longer exists
    assert str(clean(now=NOW, file=listed)) == "No clips to delete."


def test_days_for_all_projects_and_all(tmp_path: Path) -> None:
    listed = tmp_path / "projects.txt"
    a = project(tmp_path / "a", "2026-12-20_10-00-00", "2026-12-28_10-30-00", keep_days=0)
    b = project(tmp_path / "b", "2026-12-28_11-30-00")
    remember(a, listed)
    remember(b, listed)
    assert str(clean(5, NOW, listed)) == "Deleted 1 clip (0 MB) in 1 project."
    assert str(clean(0, NOW, listed)) == "Deleted 1 clip (0 MB) in 1 project."
    assert clip_names(a) == [] and clip_names(b) == ["2026-12-28_11-30-00"]  # the last hour
    assert str(clean(0, NOW, listed, spare=timedelta(0))).startswith("Deleted 1 clip")
    assert clip_names(b) == []


def test_uninstall_deletes_clips_plugin_and_settings_and_data_on_request(tmp_path: Path) -> None:
    state = tmp_path / "home" / "ctxcast"
    listed = state / "projects.txt"
    plugin = tmp_path / "home" / "skills" / "ctxcast"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text('{"name": "ctxcast"}')
    a = project(tmp_path / "a", "2026-12-28_11-59-00")
    (a / ".ctxcast" / ".gitignore").write_text("*\n")
    (a / ".ctxcast" / "STATUS.md").write_text("# Status\n")
    b = project(tmp_path / "b", "2026-12-20_10-00-00")  # no .gitignore: not touched
    remember(a, listed)
    remember(b, listed)

    lines = cleanup.uninstall(file=listed, plugin=plugin)
    assert lines[0] == "Deleted 2 clips (0 MB) in 2 projects."
    assert f"  {a / '.ctxcast'}" in lines and all(str(b) not in line for line in lines)
    assert (a / ".ctxcast" / "STATUS.md").exists()
    assert not plugin.exists() and not state.exists()

    remember(a, listed)
    assert cleanup.uninstall(True, listed, plugin)[1] == f"Deleted {a / '.ctxcast'}"
    assert not (a / ".ctxcast").exists() and (b / ".ctxcast").exists() and a.exists()


def test_uninstall_keeps_a_foreign_plugin_folder_and_a_data_dir_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = tmp_path / "state" / "projects.txt"
    plugin = tmp_path / "skills" / "ctxcast"
    plugin.mkdir(parents=True)
    a = tmp_path / "a"
    a.mkdir()
    (a / ".gitignore").write_text("*\n")  # data_dir = "." would name the project itself
    monkeypatch.setattr(cleanup, "load_config", lambda p: Config(data_dir="."))
    remember(a, listed)

    lines = cleanup.uninstall(True, listed, plugin)
    assert f"Kept {plugin}: it is not the ctxcast plugin" in lines
    assert plugin.exists() and (a / ".gitignore").exists()
