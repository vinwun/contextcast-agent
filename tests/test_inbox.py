import json

import pytest

from ctxcast import inbox


def test_encode_sends_auth_line_first() -> None:
    lines = inbox.encode("hallo", "secret").decode().splitlines()
    assert json.loads(lines[0]) == {"type": "auth", "token": "secret"}
    assert json.loads(lines[1]) == {
        "type": "user",
        "message": {"role": "user", "content": "hallo"},
    }


def test_available_needs_socket_and_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(inbox.SOCKET_VAR, r"\\.\pipe\x")
    monkeypatch.delenv(inbox.TOKEN_VAR, raising=False)
    assert not inbox.available()
    monkeypatch.setenv(inbox.TOKEN_VAR, "t")
    assert inbox.available()
