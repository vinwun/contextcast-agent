"""Settings: built-in defaults, overridden by a global file, overridden by a project file.

The project file lives in the project's data folder (``.ctxcast/config.toml``), which git
ignores, so personal settings never end up in the repository."""

import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Literal, get_args

GLOBAL_CONFIG = Path.home() / ".claude" / "ctxcast" / "config.toml"
PROJECT_CONFIG = "config.toml"  # inside the data folder


Model = Literal["haiku", "sonnet", "opus", "fable"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ConfigError(ValueError):
    """A config file has an unknown key or a value of the wrong type or range."""


@dataclass(frozen=True)
class Config:
    hotkey: str = "caps_lock"
    hotkey_mode: Literal["hold", "toggle"] = "hold"
    min_press_ms: int = 300
    language: str = "auto"  # whisper language code like "de" or "en", or "auto" to detect
    data_dir: str = ".ctxcast"  # clips, status list, project settings; global setting only
    keep_clips_days: int = 30  # older clips are deleted, in every project; 0 = keep them
    video_fps: int = 30
    video_max_px: int = 1920  # longest edge of the recorded video
    frame_max_px: int = 1280  # longest edge of the images Claude looks at (sets token cost)
    whisper_model: str = "large-v3-turbo"
    whisper_device: Literal["auto", "cuda", "cpu"] = "auto"
    sound_volume: int = 30  # start/stop tones, 0 (off) to 100
    speech_volume: int = 70  # the triage's spoken announcements, 0 (off) to 100
    # edge: Microsoft's online voices (natural, the text goes to Microsoft), falling back to
    # the computer's own voice; system: only the computer's own voice
    speech_engine: Literal["edge", "system"] = "edge"
    speech_voice: str = ""  # e.g. "de-DE-ConradNeural"; empty: one for the user's language
    # what the triage announces; reactions to what the user just said are off by default
    announce_clips: bool = False  # what was noted from each clip
    announce_actions: bool = False  # done as asked: applied, kept, taken back, dropped
    announce_results: bool = True  # an agent finished: ready to test, done, or a question
    announce_problems: bool = True  # something did not work or needs the user
    # range the triage picks from when it hands work to agents
    agent_model_min: Model = "sonnet"
    agent_model_max: Model = "opus"
    agent_effort_min: Effort = "medium"
    agent_effort_max: Effort = "high"
    max_agents: int = 0  # agents working at the same time, 0 = no limit
    # true: the triage commits each item the user accepts; false: it leaves them uncommitted
    commit_accepted: bool = True


RANGES: dict[str, tuple[int, int]] = {
    "min_press_ms": (0, 5000),
    "keep_clips_days": (0, 3650),
    "video_fps": (1, 120),
    "video_max_px": (64, 8192),
    "frame_max_px": (64, 8192),
    "sound_volume": (0, 100),
    "speech_volume": (0, 100),
    "max_agents": (0, 100),
}


def load_config(project_dir: Path, global_file: Path = GLOBAL_CONFIG) -> Config:
    """Merge the global file and the project's file (both optional) over the defaults."""
    config = Config()
    if global_file.is_file():
        config = apply(config, read_toml(global_file), source=global_file)
    project_file = project_dir / config.data_dir / PROJECT_CONFIG
    if project_file.is_file():
        values = read_toml(project_file)
        if "data_dir" in values:
            raise ConfigError(f"{project_file}: set 'data_dir' in {global_file} instead")
        config = apply(config, values, source=project_file)
    return config


def read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def apply(config: Config, values: dict[str, Any], source: Path | str = "<dict>") -> Config:
    """Return a copy of ``config`` with ``values`` set, after checking names, types, ranges."""
    types = {f.name: f.type for f in fields(Config)}
    for key, value in values.items():
        if key not in types:
            raise ConfigError(f"{source}: unknown setting '{key}'")
        _check_type(key, value, types[key], source)
        low, high = RANGES.get(key, (value, value))
        if not low <= value <= high:
            raise ConfigError(f"{source}: '{key}' must be between {low} and {high}")
    return replace(config, **values)


def _check_type(key: str, value: Any, hint: Any, source: Path | str) -> None:
    choices = get_args(hint)
    if choices and all(isinstance(c, str) for c in choices):  # a Literal of strings
        if value not in choices:
            raise ConfigError(f"{source}: '{key}' must be one of {', '.join(choices)}")
        return
    # bool is a subclass of int, so `min_press_ms = true` would pass a plain isinstance check
    if not isinstance(value, hint) or (hint is int and isinstance(value, bool)):
        raise ConfigError(f"{source}: '{key}' must be of type {hint.__name__}")
