"""The git side of the triage's items: test, keep, take back and drop an item's changes.

An item's changes are what its agent changed between its start (a commit) and its result,
which ctxcast keeps as a commit object under ``refs/ctxcast/<nnn>`` (not on any branch),
plus ``items/<nnn>.patch`` in the data folder to read. Applying an item merges, file by
file, exactly those changes into the project: lines that others changed meanwhile stay as
they are, and only when both changed the same lines does it refuse. So items can be
applied for testing together, and each can be kept as its own commit or taken back.
What ctxcast knows about an item is in ``items/<nnn>.json``.
"""

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

IDENTITY = {"GIT_AUTHOR_NAME": "ctxcast", "GIT_AUTHOR_EMAIL": "ctxcast@localhost"}
IDENTITY |= {"GIT_COMMITTER_NAME": "ctxcast", "GIT_COMMITTER_EMAIL": "ctxcast@localhost"}


NO_COMMIT = "agents and own worktrees need a first commit (ask the user first)"


class ItemError(ValueError):
    """A step that cannot be done; the message says why, for the triage to pass on."""


def parse_number(text: str) -> int:
    """Accept 9, #9 or 009."""
    try:
        number = int(str(text).lstrip("#"))
    except ValueError:
        raise ItemError(f"not an item number: {text!r}") from None
    if number < 1:
        raise ItemError(f"not an item number: {text!r}")
    return number


@dataclass
class State:
    worktree: str | None = None
    branch: str | None = None
    start: str | None = None  # commit the changes are measured from
    result: str | None = None  # commit holding the item's result
    builds_on: list[int] = field(default_factory=list)
    applied: bool = False
    kept: bool = False
    committed: bool = False


class Items:
    def __init__(self, project: Path, data_dir: str) -> None:
        top = self._run(project, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            raise ItemError(f"{project} is not a git repository: {NO_COMMIT}")
        self.top = Path(top.stdout.decode().strip())
        self.folder = (project / data_dir / "items").resolve()

    # -- commands ---------------------------------------------------------------------

    def base(self) -> str:
        """A commit of the project as it is now, applied items included, for an agent
        whose item builds on items that are not committed yet. New files count too (an
        applied item's new files are untracked); ignored files, agent worktrees and the
        data folder do not."""
        head = self._commit("HEAD")
        excluded = [".claude/worktrees"]
        with contextlib.suppress(ValueError):  # unless the data folder is outside the repo
            excluded.append(self.folder.parent.relative_to(self.top.resolve()).as_posix())
        index = self._text(self.top, "rev-parse", "--path-format=absolute", "--git-path", "index")
        with tempfile.TemporaryDirectory() as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            if Path(index.strip()).exists():  # a copy keeps git from hashing every file again
                shutil.copyfile(index.strip(), env["GIT_INDEX_FILE"])
            else:
                self._run_ok(self.top, "read-tree", head, env=env)
            pathspec = [".", *(f":(exclude){path}" for path in excluded)]
            self._run_ok(self.top, "add", "-A", "--", *pathspec, env=env)
            tree = self._text(self.top, "write-tree", env=env).strip()
        if tree == self._text(self.top, "rev-parse", f"{head}^{{tree}}").strip():
            return head
        message = ["-m", "ctxcast base"]
        return self._text(self.top, "commit-tree", tree, "-p", head, *message, env=IDENTITY).strip()

    def register(
        self,
        number: int,
        start: str,
        agent_id: str | None = None,
        worktree: Path | None = None,
        branch: str | None = None,
        builds_on: list[int] | None = None,
    ) -> str:
        """Remember an item's agent (when it starts), so the other commands need only the
        number."""
        if worktree is None:
            if not agent_id:
                raise ItemError("give the agent's id or its worktree")
            worktree = self.top / ".claude" / "worktrees" / f"agent-{agent_id}"
        worktree = worktree.resolve()
        if branch is None:  # Claude Code names an agent's branch after its worktree folder
            branch = f"worktree-{worktree.name}"
        state = self._load(number)
        state.start = self._commit(start)
        state.worktree, state.branch = str(worktree), branch
        state.builds_on = sorted(set(builds_on or []) - {number})
        self._save(number, state)
        after = f", builds on {self._refs(state.builds_on)}" if state.builds_on else ""
        return f"#{number}: agent {worktree.name}, start {state.start[:7]}{after}"

    def worktree(self, number: int, builds_on: list[int] | None = None) -> str:
        """A worktree for a small change the triage makes itself, registered like an
        agent's, so the project stays untouched until the user asks to test it. Gives the
        same worktree again while it exists, for a fix after testing."""
        state = self._load(number)
        if state.worktree and Path(state.worktree).is_dir():
            return f"#{number}: change the files under {state.worktree}"
        start = self.base() if builds_on else self._commit("HEAD")
        path = self.top / ".claude" / "worktrees" / f"item-{number:03d}"
        self._run_ok(self.top, "worktree", "add", "--detach", str(path), start)
        self.register(number, start, worktree=path, branch="", builds_on=builds_on)
        return f"#{number}: change the files under {path.resolve()}"

    def test(self, number: int) -> str:
        """Merge the item's changes into the project, uncommitted and unstaged."""
        state = self._load(number)
        if state.applied:
            return f"#{number} is already applied for testing"
        for other in state.builds_on:
            if not (self._load(other).applied or self._load(other).kept):
                raise ItemError(
                    f"#{number} builds on #{other}, which is not in the project: "
                    f"test #{other} first"
                )
        self._snapshot(number, state)
        if not state.result:
            raise ItemError(f"#{number} has no changes")
        merged, conflicts = self._merge(state.start, state.result, onto=None)
        if conflicts:
            raise ItemError(f"#{number} cannot be applied: {self._in_the_way(number, conflicts)}")
        self._write(merged)
        state.applied = True
        self._save(number, state)
        return f"#{number} applied for testing: {', '.join(merged)}"

    def keep(self, number: int, messages: list[str], commit: bool) -> str:
        """Keep the item: commit exactly its changes, or leave them uncommitted. An item
        kept uncommitted can still be committed later on its own."""
        state = self._load(number)
        if state.committed or (state.kept and not commit):
            return f"#{number} is already kept"
        if commit and not messages:
            raise ItemError("a commit message is needed (-m)")
        for other in state.builds_on:
            base = self._load(other)
            if not (base.committed if commit else base.kept):
                done = "commit" if commit else "keep"
                raise ItemError(f"#{number} builds on #{other}: {done} #{other} first")
        if commit:
            staged = self._text(self.top, "diff", "--cached", "--name-only").split()
            if staged:
                raise ItemError(f"other changes are staged: {', '.join(staged)}")
        if not (state.applied or state.kept):
            self.test(number)
            state = self._load(number)
        result = f"#{number} kept, not committed"
        if commit:
            merged, conflicts = self._merge(state.start, state.result, onto="HEAD")
            if conflicts:
                raise ItemError(
                    f"#{number} cannot be committed on its own, the last commit changed the "
                    f"same lines in {', '.join(conflicts)}"
                )
            self._stage(merged)
            done = self._run(self.top, "commit", *[a for m in messages for a in ("-m", m)])
            if done.returncode != 0:
                self._run(self.top, "restore", "--staged", "--", *merged)
                raise ItemError(f"commit failed: {self._err(done)}")
            sha = self._text(self.top, "rev-parse", "--short", "HEAD").strip()
            result = f"#{number} committed as {sha}"
            state.committed = True
            self._run(self.top, "update-ref", "-d", self._ref(number))
            self._patch(number).unlink(missing_ok=True)
        state.applied, state.kept = False, True
        notes = self._remove_worktree(state)
        self._save(number, state)
        return result + notes

    def back(self, number: int) -> str:
        """Take the item's changes out of the project again; they stay recorded."""
        state = self._load(number)
        if not state.applied:
            return f"#{number} is not applied"
        if not state.result:  # recorded by an earlier version, as a patch only
            self._snapshot(number, state)
        merged, conflicts = self._merge(state.result, state.start, onto=None)
        if conflicts:
            raise ItemError(
                f"#{number} cannot be taken back, its lines changed since in {', '.join(conflicts)}"
            )
        self._write(merged)
        state.applied = False
        self._save(number, state)
        return f"#{number} taken back out" + self._dependents(number)

    def drop(self, number: int) -> str:
        """Take it out if applied, keep its latest changes recorded, remove its worktree and
        branch. Also for an agent that ended without changes."""
        state = self._load(number)
        notes = ""
        if state.applied:
            self.back(number)
            state = self._load(number)
            notes = self._dependents(number)
        self._snapshot(number, state)
        notes += self._remove_worktree(state)
        self._save(number, state)
        kept = f", changes kept in {self._patch(number).name}" if state.result else ""
        return f"#{number} dropped{kept}" + notes

    # -- the result of an item --------------------------------------------------------

    def _snapshot(self, number: int, state: State) -> None:
        """Record the agent's worktree as the item's result, if it is still there."""
        worktree = Path(state.worktree) if state.worktree else None
        if worktree and worktree.is_dir() and state.start:
            self._run_ok(worktree, "add", "-A")
            tree = self._text(worktree, "write-tree").strip()
            if tree != self._text(self.top, "rev-parse", f"{state.start}^{{tree}}").strip():
                self._store_result(number, state, tree)
        elif not state.result and self._patch(number).exists():  # only a patch is left
            start = state.start or self._commit("HEAD")
            with tempfile.TemporaryDirectory() as tmp:
                env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
                self._run_ok(self.top, "read-tree", start, env=env)
                self._run_ok(self.top, "apply", "--cached", str(self._patch(number)), env=env)
                tree = self._text(self.top, "write-tree", env=env).strip()
            state.start = start
            self._store_result(number, state, tree)

    def _store_result(self, number: int, state: State, tree: str) -> None:
        assert state.start
        commit = self._text(
            self.top,
            "commit-tree",
            tree,
            "-p",
            state.start,
            "-m",
            f"ctxcast item {number}",
            env=IDENTITY,
        ).strip()
        self._run_ok(self.top, "update-ref", self._ref(number), commit)
        state.result = commit
        self.folder.mkdir(parents=True, exist_ok=True)
        patch = self._run_ok(self.top, "diff", "--binary", state.start, commit)
        self._patch(number).write_bytes(patch)
        self._save(number, state)

    # -- merging ----------------------------------------------------------------------

    def _merge(
        self, base: str | None, theirs: str | None, onto: str | None
    ) -> tuple[dict[str, str | None], list[str]]:
        """The changes from ``base`` to ``theirs``, merged file by file into the working
        tree (``onto`` None) or into a commit. Returns each path's new blob (None: the
        file is gone) and the paths where both changed the same lines."""
        assert base and theirs
        out = self._run_ok(self.top, "diff", "--name-only", "-z", "--no-renames", base, theirs)
        merged: dict[str, str | None] = {}
        conflicts = []
        for path in [p for p in out.decode().split("\0") if p]:
            old, new = self._blob(base, path), self._blob(theirs, path)
            ours = self._work_blob(path) if onto is None else self._blob(onto, path)
            if ours in (old, new):
                merged[path] = new
            elif new == old:
                continue
            elif None in (old, new, ours):
                conflicts.append(path)
            else:
                done = self._run(self.top, "merge-file", "-p", "--object-id", ours, old, new)
                if done.returncode != 0:
                    conflicts.append(path)
                    continue
                merged[path] = (
                    self._run_ok(
                        self.top, "hash-object", "-w", "--stdin", "--no-filters", input=done.stdout
                    )
                    .decode()
                    .strip()
                )
        return merged, conflicts

    def _write(self, merged: dict[str, str | None]) -> None:
        for path, blob in merged.items():
            target = self.top / path
            if blob is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(
                    self._run_ok(self.top, "cat-file", "--filters", f"--path={path}", blob)
                )

    def _stage(self, merged: dict[str, str | None]) -> None:
        for path, blob in merged.items():
            if blob is None:
                self._run_ok(self.top, "update-index", "--force-remove", "--", path)
            else:
                mode = self._mode("HEAD", path) or "100644"
                info = f"{mode},{blob},{path}"
                self._run_ok(self.top, "update-index", "--add", "--cacheinfo", info)

    def _in_the_way(self, number: int, conflicts: list[str]) -> str:
        """Which applied items or uncommitted changes touch the conflicting files."""
        reasons, explained = [], set()
        for other in sorted(self.folder.glob("*.json")):
            n = int(other.stem)
            state = self._load(n)
            if n != number and state.applied and state.start and state.result:
                touched = set(self._changed(state.start, state.result)) & set(conflicts)
                if touched:
                    reasons.append(f"#{n} ({', '.join(sorted(touched))})")
                    explained |= touched
        changed = set(self._text(self.top, "diff", "--name-only", "HEAD").split())
        own = sorted((set(conflicts) & changed) - explained)
        if own:
            reasons.append(f"uncommitted changes in {', '.join(own)}")
        rest = sorted(set(conflicts) - explained - set(own))
        if rest:
            reasons.append(f"a commit since its start changed the same lines in {', '.join(rest)}")
        return "the same lines changed by " + "; ".join(reasons)

    def _dependents(self, number: int) -> str:
        """A note if applied items build on this one."""
        found = [
            int(p.stem)
            for p in sorted(self.folder.glob("*.json"))
            if number in self._load(int(p.stem)).builds_on and self._load(int(p.stem)).applied
        ]
        return f"; {self._refs(found)} build{'s' if len(found) == 1 else ''} on it" if found else ""

    # -- git helpers ------------------------------------------------------------------

    def _remove_worktree(self, state: State) -> str:
        notes = ""
        if state.worktree and Path(state.worktree).is_dir():
            removed = self._run(self.top, "worktree", "remove", "--force", state.worktree)
            if removed.returncode != 0 and "locked" in self._err(removed):
                self._run(self.top, "worktree", "unlock", state.worktree)
                removed = self._run(self.top, "worktree", "remove", "--force", state.worktree)
            if removed.returncode != 0:
                notes += f"; worktree not removed: {self._err(removed)}"
        if (
            state.branch
            and self._run(
                self.top, "rev-parse", "--verify", "-q", f"refs/heads/{state.branch}"
            ).returncode
            == 0
        ):
            deleted = self._run(self.top, "branch", "-d", state.branch)
            if deleted.returncode != 0:
                notes += f"; branch {state.branch} not deleted: {self._err(deleted)}"
        state.worktree = state.branch = None
        return notes

    def _changed(self, a: str, b: str) -> list[str]:
        out = self._run_ok(self.top, "diff", "--name-only", "-z", "--no-renames", a, b)
        return [p for p in out.decode().split("\0") if p]

    def _blob(self, commit: str, path: str) -> str | None:
        done = self._run(self.top, "rev-parse", "--verify", "-q", f"{commit}:{path}")
        return done.stdout.decode().strip() if done.returncode == 0 else None

    def _work_blob(self, path: str) -> str | None:
        file = self.top / path
        if not file.is_file():
            return None
        return self._text(self.top, "hash-object", "-w", f"--path={path}", str(file)).strip()

    def _mode(self, commit: str, path: str) -> str | None:
        out = self._text(self.top, "ls-tree", commit, "--", path).split()
        return out[0] if out else None

    def _commit(self, rev: str) -> str:
        done = self._run(self.top, "rev-parse", "--verify", f"{rev}^{{commit}}")
        if done.returncode != 0 and rev == "HEAD":
            raise ItemError(f"the project has no commit yet: {NO_COMMIT}")
        if done.returncode != 0:
            raise ItemError(f"not a commit: {rev}")
        return done.stdout.decode().strip()

    def _ref(self, number: int) -> str:
        return f"refs/ctxcast/{number:03d}"

    @staticmethod
    def _refs(numbers: list[int]) -> str:
        return ", ".join(f"#{n}" for n in numbers)

    def _patch(self, number: int) -> Path:
        return self.folder / f"{number:03d}.patch"

    def _state(self, number: int) -> Path:
        return self.folder / f"{number:03d}.json"

    def _load(self, number: int) -> State:
        path = self._state(number)
        if not path.exists():
            return State()
        data = json.loads(path.read_text(encoding="utf-8"))
        return State(**{f.name: data[f.name] for f in fields(State) if f.name in data})

    def _save(self, number: int, state: State) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._state(number).write_text(json.dumps(asdict(state), indent=1), encoding="utf-8")

    @staticmethod
    def _run(
        cwd: Path, *args: str, env: dict[str, str] | None = None, input: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            check=False,
            input=input,
            env={**os.environ, **env} if env else None,
        )

    @staticmethod
    def _err(done: subprocess.CompletedProcess[bytes]) -> str:
        text = (done.stderr or done.stdout).decode("utf-8", "replace").strip()
        lines = [line for line in text.splitlines() if not line.startswith("warning:")]
        return " ".join(lines) or text

    def _run_ok(
        self, cwd: Path, *args: str, env: dict[str, str] | None = None, input: bytes | None = None
    ) -> bytes:
        done = self._run(cwd, *args, env=env, input=input)
        if done.returncode != 0:
            raise ItemError(f"git {args[0]} failed: {self._err(done)}")
        return done.stdout

    def _text(self, cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
        return self._run_ok(cwd, *args, env=env).decode("utf-8", "replace")
