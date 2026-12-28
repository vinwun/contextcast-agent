import subprocess
from pathlib import Path

import pytest

from ctxcast.cli import ignore_agent_worktrees


def test_agent_worktrees_are_ignored(tmp_path: Path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "sub").mkdir()
    ignore_agent_worktrees(tmp_path / "sub")  # project inside the repository
    worktree = tmp_path / ".claude" / "worktrees" / "agent-1"
    worktree.mkdir()
    (worktree / "file.txt").write_text("x")
    status = subprocess.run(
        ["git", "-C", str(tmp_path), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert status == ""


def test_no_repository_is_fine(tmp_path: Path):
    ignore_agent_worktrees(tmp_path)
    assert not (tmp_path / ".claude").exists()


def test_worktree_prints_where_to_change_the_files(tmp_path: Path, capsys):
    from ctxcast.cli import main

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.txt").write_text("x\n")
    run = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*run, "add", "a.txt"], check=True)
    subprocess.run([*run, "commit", "-qm", "base"], check=True)
    assert main(["worktree", "3", "--project", str(tmp_path)]) == 0
    folder = (tmp_path / ".claude" / "worktrees" / "item-003").resolve()
    assert capsys.readouterr().out.strip() == f"#3: change the files under {folder}"
    assert (folder / "a.txt").exists()


def test_git_note_says_what_keeps_agents_from_starting(tmp_path: Path):
    from ctxcast.cli import git_note
    from ctxcast.items import ItemError, Items

    assert "not a repository" in (git_note(tmp_path) or "")
    with pytest.raises(ItemError, match="not a git repository"):
        Items(tmp_path, ".ctxcast")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert "no commit yet" in (git_note(tmp_path) or "")
    with pytest.raises(ItemError, match="no commit yet"):
        Items(tmp_path, ".ctxcast").base()
    run = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*run, "commit", "-q", "--allow-empty", "-m", "base"], check=True)
    assert git_note(tmp_path) is None
