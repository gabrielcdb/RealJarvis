"""Fake OpenAI / ElevenLabs / audio objects used instead of the real services."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any


def text_chunks(text: str, size: int = 7) -> list[SimpleNamespace]:
    """Streamed chat completion chunks carrying ``text`` in pieces of ``size`` chars."""
    return [_chunk(content=text[i : i + size]) for i in range(0, len(text), size)]


def tool_call_chunks(
    name: str, arguments: dict[str, Any], call_id: str = "call_1", index: int = 0
) -> list[SimpleNamespace]:
    """Streamed chunks of one tool call, with the JSON arguments split across chunks."""
    args = json.dumps(arguments)
    half = len(args) // 2
    return [
        _chunk(tool_calls=[_tool_delta(index, call_id, name, "")]),
        _chunk(tool_calls=[_tool_delta(index, None, None, args[:half])]),
        _chunk(tool_calls=[_tool_delta(index, None, None, args[half:])]),
    ]


def _tool_delta(index, call_id, name, arguments):
    return SimpleNamespace(
        index=index,
        id=call_id,
        type="function" if call_id else None,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _chunk(content=None, tool_calls=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls, role=None)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, index=0, finish_reason=None)])


class FakeChatCompletions:
    def __init__(self, responses: list[list[SimpleNamespace]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs):
        # Snapshot the messages: the conversation keeps mutating its list.
        self.calls.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        if not self.responses:
            raise AssertionError("Unexpected chat completion request")
        return iter(self.responses.pop(0))


class FakeTranscriptions:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self.texts.pop(0))


class FakeOpenAI:
    """Mimics ``openai.OpenAI`` for chat completions and audio transcriptions."""

    def __init__(self, chat_responses=(), transcriptions=()) -> None:
        self.completions = FakeChatCompletions(list(chat_responses))
        self.transcriptions = FakeTranscriptions(list(transcriptions))
        self.chat = SimpleNamespace(completions=self.completions)
        self.audio = SimpleNamespace(transcriptions=self.transcriptions)


class FakeElevenLabs:
    """Mimics ``elevenlabs.client.ElevenLabs().text_to_speech.convert``."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.text_to_speech = SimpleNamespace(convert=self._convert)

    def _convert(self, voice_id, **kwargs):
        self.calls.append({"voice_id": voice_id, **kwargs})
        audio = f"MP3:{kwargs['text']}".encode()
        return iter([audio[:4], audio[4:]])


class FakeSynthesizer:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.language = "en"

    def synthesize(self, text: str) -> bytes:
        self.texts.append(text)
        return text.encode()

    def set_language(self, language: str) -> bool:
        self.language = language
        return True


class FakePlayer:
    def __init__(self) -> None:
        self.played: list[bytes] = []
        self.stopped = 0

    def play(self, audio: bytes) -> None:
        self.played.append(audio)

    def stop(self) -> None:
        self.stopped += 1


class FakeTranscriber:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.language = "en"
        self.received: list[bytes] = []

    def transcribe(self, wav: bytes) -> str:
        self.received.append(wav)
        return self.texts.pop(0)
