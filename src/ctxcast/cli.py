"""The ``ctxcast`` command."""

import argparse
import logging
import os
import shutil
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import IO

import ctxcast
from ctxcast import inbox, session
from ctxcast.config import Config, ConfigError, load_config
from ctxcast.recording.clip import ensure_data_dir
from ctxcast.recording.hotkey import key_code, usage

START_TIMEOUT = 100  # seconds; below the 2 minutes Claude Code gives a command by default


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # item titles and symbols, also on Windows
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="ctxcast", description=ctxcast.__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser(
        "setup",
        help="install the Claude Code plugin (/ctxcast:start, /ctxcast:triage, /ctxcast:stop)",
    )
    start = commands.add_parser(
        "start",
        help="start recording in the background for this Claude Code session",
        description="Run from Claude Code (the plugin's /ctxcast:start does). Returns once "
        "the recorder is ready; it stops with 'ctxcast stop', when another recorder starts, "
        "or when the session ends.",
    )
    commands.add_parser("stop", help="stop the running recorder")
    say = commands.add_parser("say", help="speak a short announcement through the recorder")
    say.add_argument("text", nargs="+", help="what to say")
    say.add_argument("--lang", default="", help="language of the text, like de or en")
    say.add_argument("--project", type=Path, default=Path.cwd(), help="project folder")
    clean = commands.add_parser(
        "clean", help="delete old clips (keep_clips_days) in all projects ctxcast recorded in"
    )
    limit = clean.add_mutually_exclusive_group()
    limit.add_argument("--days", type=int, help="older than this, in every project")
    limit.add_argument("--all", action="store_true", help="all of them, in every project")
    uninstall = commands.add_parser(
        "uninstall",
        help="delete all clips, the Claude Code plugin and ctxcast's settings (then: pipx "
        "uninstall contextcast-agent)",
    )
    uninstall.add_argument(
        "--data", action="store_true", help="also delete the data folders (.ctxcast) of projects"
    )
    record = commands.add_parser(
        "record",
        help="record in the foreground (clips are sent to the Claude Code session that "
        "runs this command, or printed)",
    )
    record.add_argument("--print", action="store_true", help="print messages, do not send them")
    for sub in (start, record):
        sub.add_argument("--project", type=Path, default=Path.cwd(), help="project folder")

    frames = commands.add_parser(
        "frames",
        help="extract more frames or crops from a clip",
        description="Images go to <clip>/frames/more/. Times are seconds from the clip "
        "start; crop coordinates are pixels of the clip's prepared frames.",
    )
    frames.add_argument("clip", type=Path, help="clip folder")
    frames.add_argument("--at", type=float, nargs="+", default=[], metavar="T", help="times")
    frames.add_argument("--from", dest="start", type=float, help="range start")
    frames.add_argument("--to", dest="end", type=float, help="range end")
    frames.add_argument("--fps", type=float, default=5.0, help="frames per second in a range")
    frames.add_argument(
        "--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"), help="region to cut out"
    )
    frames.add_argument(
        "--scale", type=float, help="image pixels per prepared-frame pixel (enlarges crops)"
    )
    frames.add_argument("--sheet", action="store_true", help="all times in one labelled grid")
    frames.add_argument("--cols", type=int, help="columns of the sheet")
    frames.add_argument("--max-px", type=int, help="longest edge of each image or sheet")

    _item_commands(commands)
    _status_command(commands)

    args = parser.parse_args(argv)
    handlers = {
        "setup": _setup,
        "start": _start,
        "stop": _stop,
        "say": _say,
        "clean": _clean,
        "uninstall": _uninstall,
        "status": _status,
        "record": _record,
        "frames": _frames,
        **dict.fromkeys(("agent", "base", "worktree", "test", "keep", "back", "drop"), _item),
    }
    try:
        return handlers[args.command](args)
    except (ConfigError, ValueError, OSError) as exc:
        print(f"ctxcast: {exc}", file=sys.stderr)
        return 2


def _setup(args: argparse.Namespace) -> int:
    from ctxcast.install import install

    path = install()
    print(f"Claude Code plugin installed in {path}")
    print("Restart Claude Code (or run /reload-plugins), then use /ctxcast:start in a chat.")
    if shutil.which("ffmpeg") is None:
        print("Note: ffmpeg is not on the PATH yet; recording needs it.")
    return 0


def _item_commands(commands: argparse._SubParsersAction) -> None:
    """The triage's routine: one call for each step with an item's changes."""
    names = ("agent", "worktree", "test", "keep", "back", "drop")
    agent = commands.add_parser(
        "agent", help="remember an item's agent when it starts (worktree, start commit)"
    )
    agent.add_argument("--id", dest="agent_id", help="the agent's id (gives its worktree)")
    agent.add_argument("--worktree", type=Path, help="the agent's worktree, instead of --id")
    agent.add_argument("--start", required=True, help="the commit the agent starts from")
    agent.add_argument("--branch", help="its branch (default: from the worktree's name)")
    commands.add_parser(
        "base", help="a commit of the project as it is now, for an agent building on items"
    ).add_argument("--project", type=Path, default=Path.cwd(), help="project folder")
    commands.add_parser("worktree", help="a worktree for a small change the triage makes itself")
    commands.add_parser("test", help="apply an item's changes for testing, uncommitted")
    keep = commands.add_parser(
        "keep", help="keep an item: commit exactly its changes, or leave them (commit_accepted)"
    )
    keep.add_argument("-m", dest="messages", action="append", default=[], help="commit message")
    keep.add_argument(
        "--commit", action="store_true", help="commit it even if accepted items are not committed"
    )
    commands.add_parser("back", help="take an applied item's changes out again")
    commands.add_parser("drop", help="take it out, keep its patch, remove its worktree")
    for name in names:  # the number first, as in "ctxcast agent 3 --id ..."
        sub = commands.choices[name]
        sub.add_argument("item", help="item number, e.g. 9")
        sub.add_argument("--project", type=Path, default=Path.cwd(), help="project folder")
    for name in ("agent", "worktree"):
        commands.choices[name].add_argument(
            "--builds-on", nargs="+", default=[], metavar="N", help="items this one builds on"
        )


def _status_command(commands: argparse._SubParsersAction) -> None:
    from ctxcast.status import SECTIONS

    status = commands.add_parser(
        "status",
        help="put an item first into a section of STATUS.md (moves it, or adds it)",
        description="Keeps the other sub-bullets and the title unless given. The section's "
        "heading is needed only when the list has no such section yet.",
    )
    status.add_argument("item", help="item number, e.g. 9")
    status.add_argument("section", choices=list(SECTIONS), help="where it goes")
    status.add_argument("--title", help='for a new item or a new title: "✨ Sort by date"')
    status.add_argument(
        "-s", dest="subs", action="append", help="a sub-bullet (replaces the old ones)"
    )
    status.add_argument("--no-subs", action="store_true", help="remove its sub-bullets")
    status.add_argument("--heading", help="the section's heading in the user's language")
    status.add_argument("--project", type=Path, default=Path.cwd(), help="project folder")


def _status(args: argparse.Namespace) -> int:
    from ctxcast.items import parse_number
    from ctxcast.status import put

    if args.subs and args.no_subs:
        raise ValueError("give -s or --no-subs, not both")
    config = load_config(args.project)
    file = args.project / config.data_dir / "STATUS.md"
    subs = [] if args.no_subs else args.subs
    print(put(file, parse_number(args.item), args.section, args.title, subs, args.heading))
    return 0


def _item(args: argparse.Namespace) -> int:
    from ctxcast.items import Items, parse_number

    config = load_config(args.project)
    items = Items(args.project, config.data_dir)
    if args.command == "base":
        print(items.base())
        return 0
    number = parse_number(args.item)
    if args.command == "agent":
        builds_on = [parse_number(n) for n in args.builds_on]
        print(
            items.register(number, args.start, args.agent_id, args.worktree, args.branch, builds_on)
        )
    elif args.command == "worktree":
        print(items.worktree(number, [parse_number(n) for n in args.builds_on]))
    elif args.command == "keep":
        print(items.keep(number, args.messages, config.commit_accepted or args.commit))
    else:
        print(getattr(items, args.command)(number))
    return 0


def _load(project: Path) -> Config:
    config = load_config(project)
    if (project / config.data_dir).is_dir():  # e.g. created by hand for its config.toml
        ensure_data_dir(project / config.data_dir)
    key_code(config.hotkey)  # fail now on an unknown key, not in the background
    if shutil.which("ffmpeg") is None:
        raise ConfigError("ffmpeg not found on PATH")
    return config


def _record(args: argparse.Namespace) -> int:
    config = _load(args.project)
    _setup_logging()
    from ctxcast.recording.recorder import Recorder

    send = not args.print and inbox.available()
    log = logging.getLogger("ctxcast")
    log.info("clips go to %s", "the Claude Code session" if send else "this terminal")
    lease = session.Lease(args.project, usage(config.hotkey, config.hotkey_mode))
    try:
        Recorder(config, args.project, inbox.send if send else _print).run(lease)
    finally:
        lease.release()
    return 0


def git_note(project: Path) -> str | None:
    """What keeps agents from starting in this project, if anything: they work in git
    worktrees, which need a repository with a commit."""

    def git(*args: str) -> int:
        cmd = ["git", "-C", str(project), *args]
        return subprocess.run(cmd, capture_output=True, timeout=10).returncode

    try:
        top, head = git("rev-parse", "--show-toplevel"), git("rev-parse", "--verify", "-q", "HEAD")
    except (OSError, subprocess.SubprocessError):
        return "not installed; agents cannot start without it"
    if top != 0:
        return "not a repository; agents can start after git init and a first commit"
    if head != 0:
        return "no commit yet; agents can start after a first commit"
    return None


def ignore_agent_worktrees(project: Path) -> None:
    """Keep the triage's agent worktrees (Claude Code puts them in .claude/worktrees/ of
    the repository) out of git status, without touching the project's own .gitignore."""
    try:
        top = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return  # no git, or not a repository
    ignore = Path(top) / ".claude" / "worktrees" / ".gitignore"
    if not ignore.exists():
        ignore.parent.mkdir(parents=True, exist_ok=True)
        ignore.write_text("*\n", encoding="utf-8")


def _start(args: argparse.Namespace) -> int:
    if not inbox.available():
        print(
            "ctxcast: no Claude Code session to send clips to. Run this from Claude Code "
            "(/ctxcast:start), or use 'ctxcast record' in a terminal.",
            file=sys.stderr,
        )
        return 2
    config = _load(args.project)
    ignore_agent_worktrees(args.project)
    previous = session.running()
    this_session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if previous and previous.ready and previous.session == this_session:
        print(f"Already recording for this session: {previous.usage}.")
        _print_details(config, args.project)
        return 0

    session.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "ctxcast", "record", "--project", str(args.project.resolve())]
    with session.LOG_FILE.open("wb") as log:
        proc = _spawn_detached(cmd, log)

    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        state = session.read()
        if state is not None and state.pid == proc.pid and state.ready:
            if previous and previous.session != this_session:
                print("(The recorder of another session was stopped.)")
            how = usage(config.hotkey, config.hotkey_mode)
            print(f"Recording: {how}. Clips arrive in this session.")
            _print_details(config, args.project)
            return 0
        if proc.poll() is not None:
            print("ctxcast: the recorder failed to start:", file=sys.stderr)
            print(_tail(session.LOG_FILE), file=sys.stderr)
            return 1
        time.sleep(0.3)
    print(f"The recorder is still starting (downloading the speech model?): {session.LOG_FILE}")
    return 0


def _print_details(config: Config, project: Path) -> None:
    """What the triage needs to know besides how to record."""
    print(f"Data folder: {(project / config.data_dir).resolve()}")
    if note := git_note(project):
        print(f"Git: {note}")
    low = f"{config.agent_model_min}/{config.agent_effort_min}"
    high = f"{config.agent_model_max}/{config.agent_effort_max}"
    limit = f"at most {config.max_agents} at once" if config.max_agents else "no limit"
    print(f"Agents (model/effort): from {low} to {high}, {limit}")
    if config.commit_accepted:
        print("Accepted items: committed one by one")
    else:
        print("Accepted items: left uncommitted, the user commits them")
    kinds = [
        kind
        for kind, on in (
            ("clips", config.announce_clips),
            ("actions", config.announce_actions),
            ("results", config.announce_results),
            ("problems", config.announce_problems),
        )
        if on
    ]
    if not config.speech_volume or not kinds:
        print("Announcements: off")
    else:
        print(f"Announcements: {', '.join(kinds)}")


def _stop(args: argparse.Namespace) -> int:
    state = session.stop()
    print("Recorder stopped." if state else "No recorder was running.")
    return 0


def _say(args: argparse.Namespace) -> int:
    from ctxcast.recording import speech

    if not load_config(args.project).speech_volume:
        print("Announcements are off (speech_volume = 0).")
        return 0
    state = session.running()
    if state is None or not state.ready:
        print("No recorder is running; nothing said.")
        return 0
    speech.enqueue(" ".join(args.text), args.lang.lower())
    print("Queued.")
    return 0


def _clean(args: argparse.Namespace) -> int:
    from ctxcast import cleanup

    if args.days is not None and args.days < 1:
        raise ValueError("--days must be 1 or more (--all deletes all)")
    spare = cleanup.SPARE
    if args.all and session.running() is None:
        spare = timedelta(0)  # no recorder, so no clip is in the works
    elif args.all:
        print("A recorder is running: clips of the last hour stay.")
    print(cleanup.clean(0 if args.all else args.days, spare=spare))
    return 0


def _uninstall(args: argparse.Namespace) -> int:
    from ctxcast import cleanup

    if session.stop():
        print("Recorder stopped.")
    if session.running():
        raise OSError("the recorder is still running; try again in a moment")
    for line in cleanup.uninstall(args.data):
        print(line)
    print("Restart Claude Code. To remove ctxcast itself: pipx uninstall contextcast-agent")
    return 0


def _frames(args: argparse.Namespace) -> int:
    from ctxcast.recording.frames import Region, more, range_times

    times = list(args.at)
    if args.start is not None or args.end is not None:
        if args.start is None or args.end is None or args.end < args.start or args.fps <= 0:
            raise ValueError("a range needs --from and --to (from <= to) and --fps > 0")
        times += range_times(args.start, args.end, args.fps)
    if not times:
        raise ValueError("give times with --at, or a range with --from and --to")
    if not (args.clip / "meta.json").is_file():
        raise ValueError(f"{args.clip} is not a ctxcast clip folder")
    if shutil.which("ffmpeg") is None:
        raise ConfigError("ffmpeg not found on PATH")

    if (args.scale is not None and args.scale <= 0) or (args.cols is not None and args.cols < 1):
        raise ValueError("--scale and --cols must be positive")

    max_px = args.max_px or load_config(Path.cwd()).frame_max_px
    region = Region(*args.crop) if args.crop else None
    images = more(args.clip, times, max_px, region, args.scale, args.sheet, args.cols)
    print("(scale: image pixels per prepared-frame pixel; cursor in prepared-frame pixels)")
    for image in images:
        reduced = f", reduced to fit {max_px} px" if image.reduced else ""
        size = f"{image.width}x{image.height}"
        if len(image.times) > 1:
            rows = -(-len(image.times) // image.columns)
            print(
                f"{image.path}  {size}  {image.columns}x{rows} cells, scale {image.scale}{reduced}"
            )
            print("  times, row by row: " + " ".join(f"{t:.2f}" for t in image.times))
        else:
            where = (
                f"cursor {image.cursor[0]},{image.cursor[1]}" if image.cursor else "cursor hidden"
            )
            print(f"{image.path}  {size}  scale {image.scale}{reduced}  {where}")
    return 0


def _spawn_detached(cmd: list[str], log: IO[bytes]) -> subprocess.Popen[bytes]:
    """Start ``cmd`` so that it outlives the shell Claude Code ran this command in."""
    io = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": log}
    if sys.platform != "win32":
        return subprocess.Popen(cmd, start_new_session=True, **io)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(
            cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **io
        )
    except OSError:  # the job of the calling shell does not allow breaking away
        return subprocess.Popen(cmd, creationflags=flags, **io)


def _tail(path: Path, lines: int = 15) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return f"(no log at {path})"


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
