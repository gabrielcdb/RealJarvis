import pytest

from realjarvis.config import (
    DEFAULT_SYSTEM_PROMPT,
    Config,
    ConfigError,
    find_config_file,
    load_config,
)


def test_defaults_without_file_or_env():
    config = load_config(env={}, search=False)
    assert config == Config()
    assert config.system_prompt == DEFAULT_SYSTEM_PROMPT
    assert config.openai_api_key is None
    assert not config.llm_model.startswith(("gpt-3.5", "text-davinci"))


def test_file_values_and_types(tmp_path):
    path = tmp_path / "jarvis.toml"
    path.write_text(
        'llm_model = "my-model"\ntts_backend = "gtts"\nsilence_ms = 1200\nshow_ui = false\n',
        encoding="utf-8",
    )
    config = load_config(path, env={})
    assert config.llm_model == "my-model"
    assert config.tts_backend == "gtts"
    assert config.silence_ms == 1200
    assert config.show_ui is False


def test_environment_overrides_file(tmp_path):
    path = tmp_path / "jarvis.toml"
    path.write_text('openai_api_key = "from-file"\nllm_model = "file-model"\n', encoding="utf-8")
    env = {"OPENAI_API_KEY": "from-env", "REALJARVIS_LLM_MODEL": "env-model"}
    config = load_config(path, env=env)
    assert config.openai_api_key == "from-env"
    assert config.llm_model == "env-model"


def test_env_points_to_config_file(tmp_path):
    path = tmp_path / "custom.toml"
    path.write_text('language = "fr"\n', encoding="utf-8")
    assert load_config(env={"REALJARVIS_CONFIG": str(path)}).language == "fr"


def test_find_config_file_in_working_directory(tmp_path):
    (tmp_path / "realjarvis.toml").write_text("", encoding="utf-8")
    assert find_config_file({}, cwd=tmp_path) == tmp_path / "realjarvis.toml"


@pytest.mark.parametrize(
    "content, message",
    [
        ('tts_backend = "robot"\n', "tts_backend"),
        ('asr_backend = "x"\n', "asr_backend"),
        ('recorder = "x"\n', "recorder"),
        ("max_tool_rounds = 0\n", "max_tool_rounds"),
        ("silence_ms = -1\n", "silence_ms"),
        ('silence_ms = "long"\n', "integer"),
        ('favourite_colour = "blue"\n', "Unknown setting"),
        ("this is not toml", "Invalid TOML"),
    ],
)
def test_invalid_files(tmp_path, content, message):
    path = tmp_path / "bad.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_config(path, env={})


def test_missing_explicit_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml", env={})


def test_redacted_hides_keys():
    data = Config(openai_api_key="sk-secret").redacted()
    assert data["openai_api_key"] == "<set>"
    assert data["elevenlabs_api_key"] == "<missing>"
    assert "sk-secret" not in repr(Config(openai_api_key="sk-secret"))
