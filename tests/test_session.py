import os
from pathlib import Path

import pytest

from ctxcast import session
from ctxcast.session import Lease, State


@pytest.fixture
def state_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("CLAUDE_PID", raising=False)
    return tmp_path / "recorder.json"


def test_lease_is_held_until_stopped(state_file: Path) -> None:
    lease = Lease(Path("proj"), "hold Caps Lock and talk", state_file)
    assert lease.lost() is None
    lease.ready()
    assert session.read(state_file).ready
    state_file.unlink()  # what 'ctxcast stop' does
    assert lease.lost() == "stopped"


def test_a_newer_recorder_takes_over(state_file: Path) -> None:
    lease = Lease(Path("proj"), "hold Caps Lock and talk", state_file)
    session.write(State(pid=os.getpid() + 1, project="other"), state_file)
    assert lease.lost() == "another recorder took over the hotkey"
    lease.release()  # must not remove the newer recorder's state
    assert state_file.exists()


def test_lease_ends_with_the_claude_session(
    state_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))
    lease = Lease(Path("proj"), "hold Caps Lock and talk", state_file)
    assert lease.lost() is None
    monkeypatch.setattr(session, "process_alive", lambda pid: False)
    assert lease.lost() == "the Claude Code session has ended"


def test_process_alive() -> None:
    assert session.process_alive(os.getpid())
    assert not session.process_alive(2**22 + 3)  # far above usual process ids


def test_stop_without_recorder(state_file: Path) -> None:
    assert session.stop(state_file) is None
