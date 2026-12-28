import subprocess
from pathlib import Path

import pytest

from ctxcast.items import ItemError, Items, parse_number

LINES = "".join(f"{i}\n" for i in range(1, 21))


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=True)
    return done.stdout.decode().replace("\r\n", "\n")  # files are written with CRLF on Windows


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    git(tmp_path, "init", "-q", "-b", "main", str(project))
    for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
        git(project, "config", key, value)
    git(project, "config", "core.autocrlf", "false")
    (project / "app.txt").write_text(LINES)
    (project / "other.txt").write_text("x\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "base")
    return project


def agent(
    repo: Path, number: int, change: dict[str, str], start: str = "HEAD", builds_on=()
) -> Path:
    """An agent's worktree with ``change`` (file -> "old>new" line, or ">new" to append)."""
    items = Items(repo, ".ctxcast")
    start = git(repo, "rev-parse", start).strip()
    items.register(number, start, agent_id=str(number), builds_on=list(builds_on))
    worktree = repo / ".claude" / "worktrees" / f"agent-{number}"
    git(repo, "worktree", "add", "-q", "-b", f"worktree-agent-{number}", str(worktree), start)
    for name, edit in change.items():
        old, new = edit.split(">")
        path = worktree / name
        lines = path.read_text().splitlines() if path.exists() else []
        lines = [new if line == old else line for line in lines] if old else [*lines, new]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{line}\n" for line in lines))
    return worktree


def status(repo: Path) -> str:
    return git(repo, "status", "--porcelain", "--untracked-files=no")


def text(repo: Path) -> str:
    return (repo / "app.txt").read_text()


def test_parse_number() -> None:
    assert parse_number("#9") == parse_number("009") == parse_number("9") == 9
    with pytest.raises(ItemError):
        parse_number("nine")


def test_test_and_keep_commits_only_the_item(repo: Path) -> None:
    worktree = agent(repo, 4, {"app.txt": "2>TWO", "new.txt": ">n"})
    items = Items(repo, ".ctxcast")
    (repo / "other.txt").write_text("x\nmine\n")  # the user's own work

    assert items.test(4) == "#4 applied for testing: app.txt, new.txt"
    assert items.test(4) == "#4 is already applied for testing"
    assert items.keep(4, ["Fixed two"], commit=True).startswith("#4 committed as ")

    shown = git(repo, "show", "--name-only", "--format=%s", "HEAD").splitlines()
    assert shown == ["Fixed two", "", "app.txt", "new.txt"]
    assert status(repo) == " M other.txt\n"
    assert not worktree.exists()
    assert "worktree-agent-4" not in git(repo, "branch")
    assert "refs/ctxcast" not in git(repo, "for-each-ref")


def test_items_in_the_same_file_apply_together_and_commit_in_any_order(repo: Path) -> None:
    agent(repo, 4, {"app.txt": "3>THREE"})
    agent(repo, 7, {"app.txt": "5>FIVE"})  # within #4's context: a plain patch would fail
    items = Items(repo, ".ctxcast")

    items.test(4)
    items.test(7)
    assert "THREE\n4\nFIVE\n" in text(repo)

    items.keep(7, ["Changed five"], commit=True)  # #7 first, #4 still only applied
    committed = git(repo, "show", "HEAD:app.txt")
    assert "FIVE" in committed and "THREE" not in committed
    items.keep(4, ["Changed three"], commit=True)
    assert "THREE\n4\nFIVE\n" in git(repo, "show", "HEAD:app.txt")
    assert status(repo) == ""


def test_same_lines_are_refused_and_back_takes_out_only_the_item(repo: Path) -> None:
    agent(repo, 4, {"app.txt": "2>TWO"})
    agent(repo, 7, {"app.txt": "15>FIFTEEN"})
    agent(repo, 8, {"app.txt": "2>ZWEI"})
    items = Items(repo, ".ctxcast")
    items.test(4)
    items.test(7)
    with pytest.raises(ItemError, match=r"#4 \(app\.txt\)"):
        items.test(8)

    assert items.back(4) == "#4 taken back out"
    assert "TWO" not in text(repo) and "FIFTEEN" in text(repo)
    assert items.test(8).startswith("#8 applied")


def test_keep_without_commit_and_staged_changes(repo: Path) -> None:
    agent(repo, 3, {"app.txt": "5>FIVE"})
    items = Items(repo, ".ctxcast")
    with pytest.raises(ItemError, match="message"):
        items.keep(3, [], commit=True)
    (repo / "other.txt").write_text("staged\n")
    git(repo, "add", "other.txt")
    with pytest.raises(ItemError, match=r"other\.txt"):
        items.keep(3, ["x"], commit=True)

    assert items.keep(3, [], commit=False) == "#3 kept, not committed"
    assert "FIVE" in text(repo)
    assert git(repo, "log", "--format=%s").split() == ["base"]

    git(repo, "restore", "--staged", "other.txt")
    assert items.keep(3, [], commit=False) == "#3 is already kept"
    assert items.keep(3, ["Five"], commit=True).startswith("#3 committed as ")  # asked later
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["app.txt"]
    assert items.keep(3, ["Five"], commit=True) == "#3 is already kept"


def test_drop_keeps_the_change_for_later(repo: Path) -> None:
    worktree = agent(repo, 12, {"app.txt": "3>THREE"})
    items = Items(repo, ".ctxcast")
    items.test(12)
    assert items.drop(12) == "#12 dropped, changes kept in 012.patch"
    assert "THREE" not in text(repo)
    assert not worktree.exists()

    assert items.test(12) == "#12 applied for testing: app.txt"
    assert "THREE" in text(repo)


def test_drop_cleans_up_an_agent_without_changes(repo: Path) -> None:
    worktree = agent(repo, 6, {})
    assert Items(repo, ".ctxcast").drop(6) == "#6 dropped"
    assert not worktree.exists()
    assert "worktree-agent-6" not in git(repo, "branch")


def test_an_item_building_on_another(repo: Path) -> None:
    agent(repo, 5, {"app.txt": "10>TEN"})
    items = Items(repo, ".ctxcast")
    items.test(5)
    agent(repo, 9, {"app.txt": "15>FIFTEEN"}, start=items.base(), builds_on=[5])

    with pytest.raises(ItemError, match="commit #5 first"):
        items.keep(9, ["x"], commit=True)
    assert items.test(9) == "#9 applied for testing: app.txt"
    assert items.back(5) == "#5 taken back out; #9 builds on it"
    items.test(5)
    items.keep(5, ["Ten"], commit=True)
    items.keep(9, ["Fifteen"], commit=True)
    committed = git(repo, "show", "HEAD:app.txt")
    assert "TEN" in committed and "FIFTEEN" in committed
    assert git(repo, "show", "--stat", "--format=", "HEAD").count("|") == 1
    assert "FIFTEEN" in git(repo, "show", "HEAD") and "+TEN" not in git(repo, "show", "HEAD")


def test_base_has_new_files_of_applied_items(repo: Path) -> None:
    items = Items(repo, ".ctxcast")
    assert items.base() == git(repo, "rev-parse", "HEAD").strip()  # nothing changed
    agent(repo, 5, {"app.txt": "10>TEN", "voices/a.txt": ">a"})
    items.test(5)  # voices/a.txt is untracked in the project now

    files = git(repo, "ls-tree", "-r", "--name-only", items.base()).split()
    assert files == ["app.txt", "other.txt", "voices/a.txt"]  # no worktree, no data folder
    assert status(repo) == " M app.txt\n"  # the project's own index is untouched


def test_triage_worktree_and_uncommitted_lines_in_the_way(repo: Path) -> None:
    items = Items(repo, ".ctxcast")
    folder = Path(items.worktree(3).split(" under ")[1])
    (folder / "app.txt").write_text(text(repo).replace("1\n", "ONE\n", 1))
    assert "ONE" not in text(repo)  # the project is untouched until the user tests it
    assert items.test(3) == "#3 applied for testing: app.txt"
    assert items.back(3) == "#3 taken back out"
    assert items.worktree(3) == f"#3: change the files under {folder}"  # for a fix
    assert "ONE" not in text(repo)
    assert items.drop(3).startswith("#3 dropped")
    assert not folder.exists()

    agent(repo, 5, {"app.txt": "1>UNO"})
    (repo / "app.txt").write_text(text(repo).replace("1\n", "mine\n", 1))
    with pytest.raises(ItemError, match=r"uncommitted changes in app\.txt"):
        items.test(5)
