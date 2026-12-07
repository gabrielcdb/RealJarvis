"""Conversation with the language model: history, streaming and tool calls."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .functions import FunctionRegistry, FunctionResult
from .text import SentenceBuffer

logger = logging.getLogger(__name__)

Message = dict[str, Any]
SentenceCallback = Callable[[str], None]
ActionCallback = Callable[[FunctionResult], None]


class ChatClient(Protocol):
    """The subset of ``openai.OpenAI`` used here (``client.chat.completions.create``)."""

    chat: Any


@dataclass
class ToolCall:
    id: str = ""
    name: str = ""
    arguments: str = ""

    def as_message_part(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments},
        }


@dataclass
class TurnResult:
    """Everything that happened during one user turn."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    function_results: list[FunctionResult] = field(default_factory=list)


class Conversation:
    """Keeps the chat history and runs one turn at a time against the OpenAI API.

    The model's answer is streamed: each complete sentence is handed to ``on_sentence`` (the
    TTS) as soon as it arrives. Tool calls requested by the model are executed through the
    :class:`FunctionRegistry` and their results are sent back to the model, which then
    continues its answer (up to ``max_tool_rounds`` times per turn).
    """

    def __init__(
        self,
        client: ChatClient,
        model: str,
        registry: FunctionRegistry,
        system_prompt: str,
        *,
        max_tool_rounds: int = 5,
    ) -> None:
        self.client = client
        self.model = model
        self.registry = registry
        self.max_tool_rounds = max_tool_rounds
        self.messages: list[Message] = [{"role": "system", "content": system_prompt}]

    def reset(self) -> None:
        """Forget everything except the system prompt."""
        del self.messages[1:]

    def respond(
        self,
        user_text: str,
        on_sentence: SentenceCallback | None = None,
        on_action: ActionCallback | None = None,
    ) -> TurnResult:
        """Send ``user_text`` to the model and process the (possibly tool-using) answer."""
        self.messages.append({"role": "user", "content": user_text})
        turn = TurnResult()
        speak = on_sentence or (lambda _sentence: None)

        for _round in range(self.max_tool_rounds):
            text, calls = self._stream_completion(speak)
            turn.text += text
            if not calls:
                self.messages.append({"role": "assistant", "content": text})
                break

            self.messages.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": [call.as_message_part() for call in calls],
                }
            )
            needs_followup = False
            for call in calls:
                logger.info("Tool call: %s(%s)", call.name, call.arguments)
                result = self.registry.call(call.name, call.arguments)
                turn.tool_calls.append(call)
                turn.function_results.append(result)
                self.messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result.content}
                )
                if on_action is not None and result.action:
                    on_action(result)
                needs_followup = needs_followup or result.needs_followup
            if not needs_followup:
                break
        else:
            logger.warning("Stopped after %d tool rounds", self.max_tool_rounds)

        return turn

    def _stream_completion(self, speak: SentenceCallback) -> tuple[str, list[ToolCall]]:
        kwargs: dict[str, Any] = {"model": self.model, "messages": self.messages, "stream": True}
        tools = self.registry.tool_schemas()
        if tools:
            kwargs["tools"] = tools

        stream = self.client.chat.completions.create(**kwargs)
        buffer = SentenceBuffer()
        text_parts: list[str] = []
        calls: dict[int, ToolCall] = {}

        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            if delta.content:
                text_parts.append(delta.content)
                for sentence in buffer.feed(delta.content):
                    speak(sentence)
            for part in delta.tool_calls or []:
                call = calls.setdefault(part.index, ToolCall())
                if part.id:
                    call.id = part.id
                if part.function is not None:
                    if part.function.name:
                        call.name += part.function.name
                    if part.function.arguments:
                        call.arguments += part.function.arguments

        rest = buffer.flush()
        if rest:
            speak(rest)
        return "".join(text_parts), [calls[index] for index in sorted(calls)]
