"""Speech recognition backends: OpenAI transcription API or a local Whisper model."""

from __future__ import annotations

import logging
from typing import Any, Protocol

import numpy as np

from .audio import wav_to_pcm

logger = logging.getLogger(__name__)


class Transcriber(Protocol):
    language: str | None

    def transcribe(self, wav: bytes) -> str:
        """Return the text spoken in ``wav`` (WAV bytes)."""
        ...


class OpenAITranscriber:
    """Uses ``client.audio.transcriptions`` (``whisper-1`` or a newer transcription model)."""

    def __init__(
        self, client: Any, model: str = "gpt-4o-mini-transcribe", language: str | None = None
    ) -> None:
        self.client = client
        self.model = model
        self.language = language

    def transcribe(self, wav: bytes) -> str:
        kwargs: dict[str, Any] = {"model": self.model, "file": ("speech.wav", wav, "audio/wav")}
        if self.language:
            kwargs["language"] = self.language
        result = self.client.audio.transcriptions.create(**kwargs)
        text = result if isinstance(result, str) else result.text
        return text.strip()


class LocalWhisperTranscriber:
    """Runs ``openai-whisper`` locally (``pip install realjarvis[local-asr]``)."""

    def __init__(self, model_name: str = "base", language: str | None = None) -> None:
        import whisper  # heavy optional dependency

        logger.info("Loading local Whisper model %r...", model_name)
        self.model = whisper.load_model(model_name)
        self.language = language

    def transcribe(self, wav: bytes) -> str:
        pcm, sample_rate = wav_to_pcm(wav)
        if sample_rate != 16000:
            raise ValueError("Local Whisper expects 16 kHz audio")
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        result = self.model.transcribe(audio, language=self.language, fp16=False)
        return str(result["text"]).strip()
