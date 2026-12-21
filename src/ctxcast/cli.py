"""The ``ctxcast`` command."""

import argparse
import logging
import shutil
import sys
from pathlib import Path

import ctxcast
from ctxcast import inbox
from ctxcast.config import ConfigError, load_config
from ctxcast.recording.hotkey import key_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ctxcast", description=ctxcast.__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser(
        "record",
        help="record clips with the push-to-talk key",
        description="Hold the hotkey, show and say what you mean, release. Each clip is "
        "sent to the Claude Code session that started this command, or printed.",
    )
    record.add_argument("--print", action="store_true", help="print messages, do not send them")
    record.add_argument("--project", type=Path, default=Path.cwd(), help="project folder")
    args = parser.parse_args(argv)

    _setup_logging()
    try:
        config = load_config(args.project)
        key_code(config.hotkey)
    except (ConfigError, ValueError) as exc:
        print(f"ctxcast: {exc}", file=sys.stderr)
        return 2
    if shutil.which("ffmpeg") is None:
        print("ctxcast: ffmpeg not found on PATH", file=sys.stderr)
        return 2

    from ctxcast.recording.recorder import Recorder

    send = not args.print and inbox.available()
    logging.getLogger("ctxcast").info(
        "clips go to %s", "the Claude Code session" if send else "this terminal"
    )
    Recorder(config, args.project, inbox.send if send else _print).run()
    return 0


def _setup_logging() -> None:
    """Our own messages from INFO up, other libraries only from WARNING up.

    A handler filter, because libraries (e.g. huggingface_hub for httpx) set their loggers'
    levels themselves when imported.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    handler.addFilter(lambda r: r.levelno >= logging.WARNING or r.name.startswith("ctxcast"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def _print(message: str) -> None:
    print(f"\n{message}\n", flush=True)


if __name__ == "__main__":
    sys.exit(main())
