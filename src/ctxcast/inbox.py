"""Deliver a text message to the Claude Code session that started this process.

Claude Code gives hooks and Bash commands the address of the session's inbox (a named pipe
on Windows, a Unix socket elsewhere) and a token. Only plain-text content is delivered;
content lists and images are dropped without an error.
"""

import json
import os
import socket

SOCKET_VAR = "CLAUDE_CODE_MESSAGING_SOCKET"
TOKEN_VAR = "CLAUDE_CODE_MESSAGING_TOKEN"


def available() -> bool:
    return bool(os.environ.get(SOCKET_VAR) and os.environ.get(TOKEN_VAR))


def encode(text: str, token: str) -> bytes:
    """One JSON object per line: the auth line first, then the user message."""
    lines = [
        {"type": "auth", "token": token},
        {"type": "user", "message": {"role": "user", "content": text}},
    ]
    return "".join(json.dumps(line) + "\n" for line in lines).encode()


def send(text: str) -> None:
    address = os.environ[SOCKET_VAR]
    payload = encode(text, os.environ[TOKEN_VAR])
    if address.startswith("\\\\.\\pipe\\"):
        with open(address, "wb", buffering=0) as pipe:
            pipe.write(payload)
    else:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(address.removeprefix("uds:"))
            sock.sendall(payload)
