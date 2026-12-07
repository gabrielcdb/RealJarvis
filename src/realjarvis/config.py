"""Configuration loading.

Settings come from three layers, later layers overriding earlier ones:

1. built-in defaults (the :class:`Config` dataclass),
2. an optional TOML file (``realjarvis.toml`` - gitignored, see ``realjarvis.example.toml``),
3. environment variables (``OPENAI_API_KEY``, ``ELEVENLABS_API_KEY``, ``REALJARVIS_*``).

API keys are never written anywhere by the application.
"""

from __future__ import annotations

import dataclasses
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on Python 3.10
    import tomli as tomllib

DEFAULT_SYSTEM_PROMPT = (
    "You are Jarvis, a powerful AI assistant that can perform many tasks. "
    "You are connected to a speech recognition system and a text-to-speech system, "
    "so you have ears and a voice. Keep your answers short and conversational."
)

ASR_BACKENDS = ("openai", "local-whisper")
TTS_BACKENDS = ("elevenlabs", "gtts", "pyttsx3", "none")
RECORDERS = ("sounddevice", "adintool")

CONFIG_ENV_VAR = "REALJARVIS_CONFIG"
DEFAULT_CONFIG_NAME = "realjarvis.toml"


class ConfigError(ValueError):
    """Raised when the configuration is invalid."""


@dataclass
class Config:
    """All runtime settings of the assistant."""

    openai_api_key: str | None = field(default=None, repr=False)
    elevenlabs_api_key: str | None = field(default=None, repr=False)

    # Language model (OpenAI chat completions).
    llm_model: str = "gpt-5.4-mini"
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    max_tool_rounds: int = 5

    # Speech recognition.
    asr_backend: str = "openai"
    transcription_model: str = "gpt-4o-mini-transcribe"
    local_whisper_model: str = "base"
    language: str = "en"

    # Text to speech.
    tts_backend: str = "elevenlabs"
    elevenlabs_voice_id: str = "TxGEqnHWrfWFTfGW9XjX"
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    pyttsx3_rate: int = 150
    pyttsx3_voice_index: int | None = None

    # Microphone capture and voice activity detection.
    recorder: str = "sounddevice"
    sample_rate: int = 16000
    vad_threshold: int = 500
    silence_ms: int = 800
    min_speech_ms: int = 300
    adintool_path: str = "adintool"
    adintool_port: int = 5533
    adintool_level: int = 1000

    # Window with the animated indicator.
    show_ui: bool = True

    def validate(self) -> None:
        """Raise :class:`ConfigError` if a setting is invalid."""
        _check_choice("asr_backend", self.asr_backend, ASR_BACKENDS)
        _check_choice("tts_backend", self.tts_backend, TTS_BACKENDS)
        _check_choice("recorder", self.recorder, RECORDERS)
        if not self.llm_model:
            raise ConfigError("llm_model must not be empty")
        if self.max_tool_rounds < 1:
            raise ConfigError("max_tool_rounds must be >= 1")
        for name in ("sample_rate", "silence_ms", "min_speech_ms", "vad_threshold"):
            if getattr(self, name) <= 0:
                raise ConfigError(f"{name} must be positive")

    def redacted(self) -> dict[str, Any]:
        """Return the settings as a dict with API keys masked (safe to print)."""
        data = dataclasses.asdict(self)
        for key in ("openai_api_key", "elevenlabs_api_key"):
            data[key] = "<set>" if data[key] else "<missing>"
        return data


def _check_choice(name: str, value: str, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ConfigError(f"{name} must be one of {', '.join(choices)} (got {value!r})")


_FIELD_TYPES = {f.name: f.type for f in dataclasses.fields(Config)}

ENV_OVERRIDES = {
    "OPENAI_API_KEY": "openai_api_key",
    "ELEVENLABS_API_KEY": "elevenlabs_api_key",
    "REALJARVIS_LLM_MODEL": "llm_model",
    "REALJARVIS_ASR_BACKEND": "asr_backend",
    "REALJARVIS_TTS_BACKEND": "tts_backend",
    "REALJARVIS_LANGUAGE": "language",
}


def _coerce(name: str, value: Any) -> Any:
    """Convert a raw value (from TOML or an env var) to the field's type."""
    type_name = str(_FIELD_TYPES[name])
    if value is None:
        return None
    if type_name.startswith("bool"):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if type_name.startswith("int"):
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{name} must be an integer (got {value!r})") from exc
    return str(value)


def find_config_file(env: Mapping[str, str], cwd: Path | None = None) -> Path | None:
    """Locate the config file: ``$REALJARVIS_CONFIG``, ``./realjarvis.toml``, user config dir."""
    if env.get(CONFIG_ENV_VAR):
        return Path(env[CONFIG_ENV_VAR])
    candidates = [(cwd or Path.cwd()) / DEFAULT_CONFIG_NAME]
    config_home = env.get("XDG_CONFIG_HOME") or env.get("APPDATA")
    if config_home:
        candidates.append(Path(config_home) / "realjarvis" / "config.toml")
    candidates.append(Path.home() / ".config" / "realjarvis" / "config.toml")
    return next((path for path in candidates if path.is_file()), None)


def load_config(
    path: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    *,
    search: bool = True,
) -> Config:
    """Build a validated :class:`Config` from defaults, a TOML file and the environment."""
    env = os.environ if env is None else env
    values: dict[str, Any] = {}

    file_path = Path(path) if path is not None else (find_config_file(env) if search else None)
    if file_path is not None:
        if not file_path.is_file():
            raise ConfigError(f"Config file not found: {file_path}")
        with file_path.open("rb") as fh:
            try:
                raw = tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise ConfigError(f"Invalid TOML in {file_path}: {exc}") from exc
        unknown = sorted(set(raw) - set(_FIELD_TYPES))
        if unknown:
            raise ConfigError(f"Unknown setting(s) in {file_path}: {', '.join(unknown)}")
        values.update({key: _coerce(key, value) for key, value in raw.items()})

    for env_name, field_name in ENV_OVERRIDES.items():
        if env.get(env_name):
            values[field_name] = _coerce(field_name, env[env_name])

    config = Config(**values)
    config.validate()
    return config
