"""Text-to-speech backends and audio playback."""

from __future__ import annotations

import io
import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class Synthesizer(Protocol):
    def synthesize(self, text: str) -> bytes | None:
        """Return encoded audio (MP3 or WAV) for ``text``, or ``None`` for silence."""
        ...

    def set_language(self, language: str) -> bool:
        """Switch language; return ``False`` if the backend cannot."""
        ...


class ElevenLabsSynthesizer:
    """High quality multilingual voices from ElevenLabs (paid API)."""

    def __init__(
        self,
        api_key: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        client: Any | None = None,
    ) -> None:
        if client is None:
            from elevenlabs.client import ElevenLabs

            client = ElevenLabs(api_key=api_key)
        self.client = client
        self.voice_id = voice_id
        self.model_id = model_id

    def synthesize(self, text: str) -> bytes | None:
        audio = self.client.text_to_speech.convert(
            voice_id=self.voice_id,
            text=text,
            model_id=self.model_id,
            output_format="mp3_44100_128",
        )
        if isinstance(audio, bytes):
            return audio
        return b"".join(audio)

    def set_language(self, language: str) -> bool:
        # Multilingual models detect the language from the text itself.
        return True


class GTTSSynthesizer:
    """Free Google Translate voice (``gTTS``), needs an internet connection."""

    def __init__(self, language: str = "en") -> None:
        from gtts import gTTS

        self._gtts = gTTS
        self.language = language

    def synthesize(self, text: str) -> bytes | None:
        out = io.BytesIO()
        self._gtts(text=text, lang=self.language, slow=False).write_to_fp(out)
        return out.getvalue()

    def set_language(self, language: str) -> bool:
        from gtts.lang import tts_langs

        if language not in tts_langs():
            logger.warning("gTTS does not support language %r", language)
            return False
        self.language = language
        return True


class Pyttsx3Synthesizer:
    """Offline system voices (SAPI5 / NSSpeechSynthesizer / eSpeak) via ``pyttsx3``."""

    def __init__(self, rate: int = 150, voice_index: int | None = None) -> None:
        import pyttsx3

        self.engine = pyttsx3.init()
        self.engine.setProperty("rate", rate)
        voices = self.engine.getProperty("voices") or []
        if voice_index is not None and 0 <= voice_index < len(voices):
            self.engine.setProperty("voice", voices[voice_index].id)
        self._lock = threading.Lock()

    def synthesize(self, text: str) -> bytes | None:
        with self._lock, tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.wav"
            self.engine.save_to_file(text, str(path))
            self.engine.runAndWait()
            return path.read_bytes() if path.exists() else None

    def set_language(self, language: str) -> bool:
        return False


class SilentSynthesizer:
    """No voice: answers are only printed (``tts_backend = "none"``)."""

    def synthesize(self, text: str) -> bytes | None:
        return None

    def set_language(self, language: str) -> bool:
        return True


class Player(Protocol):
    def play(self, audio: bytes) -> None:
        """Play ``audio`` and block until it has finished (or :meth:`stop` was called)."""
        ...

    def stop(self) -> None: ...


class PygamePlayer:
    """Plays MP3/WAV bytes with the ``pygame-ce`` mixer."""

    def __init__(self) -> None:
        import pygame

        self._pygame = pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        self._stopped = threading.Event()

    def play(self, audio: bytes) -> None:
        self._stopped.clear()
        sound = self._pygame.mixer.Sound(io.BytesIO(audio))
        channel = sound.play()
        while channel is not None and channel.get_busy() and not self._stopped.is_set():
            time.sleep(0.05)
        if self._stopped.is_set():
            sound.stop()

    def stop(self) -> None:
        self._stopped.set()
        self._pygame.mixer.stop()
