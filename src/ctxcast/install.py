"""``ctxcast setup``: install the Claude Code plugin (slash commands and the clip guide).

Claude Code loads a plugin placed in ``~/.claude/skills/<name>/`` on its own. The plugin's
files are templates in this package; the command they run is filled in with this Python's
path, so ``ctxcast`` does not need to be on the PATH of the shell Claude Code uses.
"""

import shutil
import sys
from importlib.metadata import version
from pathlib import Path

TEMPLATES = Path(__file__).parent / "plugin"
PLUGIN_DIR = Path.home() / ".claude" / "skills" / "ctxcast"


def command() -> str:
    """How Claude should call ctxcast: this interpreter, with forward slashes for any shell."""
    return f'"{Path(sys.executable).as_posix()}" -m ctxcast'


def install(target: Path = PLUGIN_DIR) -> Path:
    """Write the plugin to ``target``, replacing an earlier version."""
    values = {
        "{ctxcast}": command(),
        "{version}": version("contextcast-agent"),
        "{clips_skill}": (target / "skills" / "clips" / "SKILL.md").as_posix(),
    }
    files = {}  # read everything first, so a bad template leaves the old copy in place
    for source in TEMPLATES.rglob("*"):
        if source.is_file():
            text = source.read_text(encoding="utf-8")
            for key, value in values.items():
                text = text.replace(key, value)
            files[source.relative_to(TEMPLATES)] = text
    if target.exists():
        if not is_plugin(target):
            raise FileExistsError(f"{target} exists and is not the ctxcast plugin")
        shutil.rmtree(target)
    for relative, text in files.items():
        out = target / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return target


def is_plugin(target: Path) -> bool:
    """Whether ``target`` holds the ctxcast plugin (and not something else of that name)."""
    manifest = target / ".claude-plugin" / "plugin.json"
    return manifest.is_file() and '"name": "ctxcast"' in manifest.read_text("utf-8")
