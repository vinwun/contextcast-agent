from pathlib import Path

import pytest

from ctxcast.config import PROJECT_CONFIG, Config, ConfigError, apply, load_config


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_without_files(tmp_path: Path) -> None:
    assert load_config(tmp_path, global_file=tmp_path / "missing.toml") == Config()


def test_project_overrides_global(tmp_path: Path) -> None:
    global_file = write(tmp_path / "global.toml", 'language = "en"\nmin_press_ms = 200\n')
    write(tmp_path / ".ctxcast" / PROJECT_CONFIG, 'language = "fr"\n')

    config = load_config(tmp_path, global_file=global_file)

    assert config.language == "fr"
    assert config.min_press_ms == 200
    assert config.hotkey == Config().hotkey


def test_unknown_key_is_rejected() -> None:
    with pytest.raises(ConfigError, match="unknown setting 'hotkee'"):
        apply(Config(), {"hotkee": "f8"})


@pytest.mark.parametrize(
    ("key", "value"),
    [("min_press_ms", "300"), ("min_press_ms", True), ("language", 1), ("hotkey_mode", "press")],
)
def test_wrong_type_is_rejected(key: str, value: object) -> None:
    with pytest.raises(ConfigError, match=key):
        apply(Config(), {key: value})


def test_invalid_toml_names_the_file(tmp_path: Path) -> None:
    bad = write(tmp_path / "global.toml", "language = \n")
    with pytest.raises(ConfigError, match=r"global\.toml"):
        load_config(tmp_path, global_file=bad)


def test_rejects_values_out_of_range() -> None:
    with pytest.raises(ConfigError, match="between 0 and 100"):
        apply(Config(), {"sound_volume": 150})


def test_agent_range_accepts_known_models_only():
    config = apply(Config(), {"agent_model_max": "fable", "agent_effort_min": "low"})
    assert (config.agent_model_max, config.agent_effort_min) == ("fable", "low")
    with pytest.raises(ConfigError):
        apply(Config(), {"agent_model_min": "gpt"})
    with pytest.raises(ConfigError):
        apply(Config(), {"agent_effort_max": "huge"})


def test_commit_accepted_must_be_bool():
    assert apply(Config(), {"commit_accepted": False}).commit_accepted is False
    with pytest.raises(ConfigError):
        apply(Config(), {"commit_accepted": "no"})


def test_project_file_follows_data_dir_and_cannot_move_it(tmp_path: Path) -> None:
    global_file = write(tmp_path / "global.toml", 'data_dir = "feedback"\n')
    write(tmp_path / "feedback" / PROJECT_CONFIG, "commit_accepted = false\n")
    assert load_config(tmp_path, global_file=global_file).commit_accepted is False

    write(tmp_path / "feedback" / PROJECT_CONFIG, 'data_dir = "other"\n')
    with pytest.raises(ConfigError, match="data_dir"):
        load_config(tmp_path, global_file=global_file)
