"""Command line entry point: ``realjarvis`` / ``python -m realjarvis``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from . import __version__
from .asr import LocalWhisperTranscriber, OpenAITranscriber, Transcriber
from .assistant import Assistant
from .audio import AdintoolRecorder, Recorder, SoundDeviceRecorder
from .config import Config, ConfigError, load_config
from .conversation import Conversation
from .functions import FunctionRegistry, default_registry
from .tts import (
    ElevenLabsSynthesizer,
    GTTSSynthesizer,
    Player,
    Pyttsx3Synthesizer,
    SilentSynthesizer,
    Synthesizer,
)

logger = logging.getLogger("realjarvis")


def build_synthesizer(config: Config) -> Synthesizer:
    backend = config.tts_backend
    if backend == "elevenlabs" and not config.elevenlabs_api_key:
        logger.warning("ELEVENLABS_API_KEY is not set, falling back to gTTS")
        backend = "gtts"
    if backend == "elevenlabs":
        return ElevenLabsSynthesizer(
            config.elevenlabs_api_key or "",
            config.elevenlabs_voice_id,
            config.elevenlabs_model_id,
        )
    if backend == "gtts":
        return GTTSSynthesizer(config.language)
    if backend == "pyttsx3":
        return Pyttsx3Synthesizer(config.pyttsx3_rate, config.pyttsx3_voice_index)
    return SilentSynthesizer()


def build_transcriber(config: Config, client: object) -> Transcriber:
    if config.asr_backend == "local-whisper":
        return LocalWhisperTranscriber(config.local_whisper_model, config.language)
    return OpenAITranscriber(client, config.transcription_model, config.language)


def build_recorder(config: Config, on_talking) -> Recorder:
    if config.recorder == "adintool":
        return AdintoolRecorder(
            config.adintool_path, config.adintool_port, config.adintool_level, config.sample_rate
        )
    return SoundDeviceRecorder(
        config.sample_rate,
        config.vad_threshold,
        config.silence_ms,
        config.min_speech_ms,
        on_talking=on_talking,
    )


class _NullPlayer:
    def play(self, audio: bytes) -> None:
        pass

    def stop(self) -> None:
        pass


def build_assistant(
    config: Config, *, text_mode: bool = False, registry: FunctionRegistry | None = None
) -> Assistant:
    """Create the real assistant (OpenAI client, TTS backend, microphone) from ``config``."""
    from openai import OpenAI

    client = OpenAI(api_key=config.openai_api_key)
    conversation = Conversation(
        client,
        config.llm_model,
        default_registry() if registry is None else registry,
        config.system_prompt,
        max_tool_rounds=config.max_tool_rounds,
    )
    synthesizer = build_synthesizer(config)
    player: Player
    if isinstance(synthesizer, SilentSynthesizer):
        player = _NullPlayer()
    else:
        from .tts import PygamePlayer

        player = PygamePlayer()
    transcriber = build_transcriber(config, client)
    assistant = Assistant(conversation, transcriber, synthesizer, player)
    if not text_mode:

        def on_talking(talking: bool) -> None:
            assistant.state.talking = talking

        assistant.recorder = build_recorder(config, on_talking)
    return assistant


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="realjarvis", description="Speech-to-speech AI assistant (Whisper + GPT + TTS)."
    )
    parser.add_argument("--config", help="path to a TOML config file (default: auto-detect)")
    parser.add_argument(
        "--text", action="store_true", help="type your messages instead of using the microphone"
    )
    parser.add_argument("--no-ui", action="store_true", help="do not open the indicator window")
    parser.add_argument(
        "--print-config", action="store_true", help="print the effective configuration and exit"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.print_config:
        for key, value in config.redacted().items():
            print(f"{key} = {value!r}")
        return 0

    if not config.openai_api_key:
        print(
            "OPENAI_API_KEY is not set. Export it or put openai_api_key in realjarvis.toml "
            "(see realjarvis.example.toml).",
            file=sys.stderr,
        )
        return 2

    assistant = build_assistant(config, text_mode=args.text)
    assistant.start()
    try:
        if args.text:
            print("Text mode: type a message and press Enter (Ctrl+D / Ctrl+Z to quit).")
            assistant.run_text_session(_stdin_lines())
        elif config.show_ui and not args.no_ui:
            from .ui import run_window

            run_window(assistant.state, assistant.shutdown_requested)
        else:
            while not assistant.shutdown_requested.wait(0.5):  # stays Ctrl+C friendly
                pass
        if assistant.shutdown_requested.is_set():
            assistant.wait_until_idle()  # let the goodbye be spoken
    except KeyboardInterrupt:
        pass
    finally:
        assistant.stop()
    return 0


def _stdin_lines():
    while True:
        try:
            line = input("> ")
        except EOFError:
            return
        yield line
