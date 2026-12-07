"""Pure text helpers: sentence chunking for streaming TTS and voice command detection."""

from __future__ import annotations

import re
from enum import Enum

SENTENCE_END = ".!?:;"
LONG_CLAUSE_CHARS = 40


class SentenceBuffer:
    """Accumulates streamed tokens and releases speakable chunks as soon as they are complete.

    A chunk ends at sentence punctuation (``. ! ? : ;``), or at a comma once the pending text
    is longer than ``long_clause_chars`` characters, so speech can start before the model has
    finished answering.
    """

    def __init__(self, long_clause_chars: int = LONG_CLAUSE_CHARS) -> None:
        self.long_clause_chars = long_clause_chars
        self._pending = ""

    def feed(self, text: str) -> list[str]:
        """Add streamed text; return the chunks that are now complete."""
        self._pending += text
        chunks: list[str] = []
        while True:
            cut = self._find_cut(self._pending)
            if cut is None:
                break
            chunk, self._pending = self._pending[:cut], self._pending[cut:]
            if chunk.strip():
                chunks.append(chunk.strip())
        return chunks

    def flush(self) -> str | None:
        """Return whatever is left (end of the stream)."""
        rest, self._pending = self._pending.strip(), ""
        return rest or None

    def _find_cut(self, text: str) -> int | None:
        for i, char in enumerate(text):
            if char in SENTENCE_END:
                if char in ".:":
                    # Do not split "3.14" or "12:30": require whitespace after a period/colon.
                    if i + 1 == len(text):
                        return None  # maybe a number still streaming; wait for the next token
                    if not text[i + 1].isspace():
                        continue
                return i + 1
            if char == "," and i >= self.long_clause_chars:
                return i + 1
        return None


class VoiceCommand(Enum):
    MUTE = "mute"
    UNMUTE = "unmute"


_MUTE_WORDS = ("quiet", "silence", "shut up", "shut-up", "stop talking", "tais-toi")
_UNMUTE_WORDS = ("jarvis", "unmute", "speak", "parle")


def detect_voice_command(text: str) -> VoiceCommand | None:
    """Recognize the built-in mute/unmute voice commands in a transcription.

    Mute words win over unmute words ("Jarvis, quiet!" mutes).
    """
    normalized = " " + re.sub(r"[^\w\s-]", " ", text.lower()) + " "
    normalized = re.sub(r"\s+", " ", normalized)
    if any(f" {word} " in normalized for word in _MUTE_WORDS):
        return VoiceCommand.MUTE
    if any(f" {word} " in normalized for word in _UNMUTE_WORDS):
        return VoiceCommand.UNMUTE
    return None
