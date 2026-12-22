from pathlib import Path

import pytest

from ctxcast.install import command, install


def test_install_fills_in_the_command(tmp_path: Path) -> None:
    target = install(tmp_path / "ctxcast")
    record = (target / "skills" / "start" / "SKILL.md").read_text(encoding="utf-8")
    assert f"{command()} start" in record
    manifest = (target / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    assert "{version}" not in manifest
    install(target)  # updating an installed plugin works


def test_install_does_not_replace_a_foreign_folder(tmp_path: Path) -> None:
    (tmp_path / "ctxcast").mkdir()
    (tmp_path / "ctxcast" / "SKILL.md").write_text("mine", encoding="utf-8")
    with pytest.raises(FileExistsError):
        install(tmp_path / "ctxcast")
