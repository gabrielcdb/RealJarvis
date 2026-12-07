"""Functions the language model can call (OpenAI "tools").

Add a capability by registering a Python callable together with a JSON schema of its
parameters::

    registry = FunctionRegistry()

    @registry.register(
        description="Open a web page in the default browser",
        parameters={"type": "object", "properties": {"url": {"type": "string"}}},
    )
    def open_page(url: str) -> FunctionResult:
        webbrowser.open(url)
        return FunctionResult(content=f"Opened {url}")
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class FunctionResult:
    """What a function returns.

    ``content`` is sent back to the model as the tool output. ``action`` optionally asks the
    assistant to do something itself (e.g. ``"shutdown"`` or ``"change_language"``), with
    ``action_args`` as parameters. When ``needs_followup`` is false the model is not asked to
    comment on the result.
    """

    content: str
    action: str | None = None
    action_args: dict[str, Any] = field(default_factory=dict)
    needs_followup: bool = True


@dataclass
class RegisteredFunction:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., FunctionResult | str | dict[str, Any]]

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


EMPTY_PARAMETERS: dict[str, Any] = {"type": "object", "properties": {}}


class FunctionRegistry:
    """Maps tool names to Python callables and produces the OpenAI ``tools`` list."""

    def __init__(self) -> None:
        self._functions: dict[str, RegisteredFunction] = {}

    def __contains__(self, name: object) -> bool:
        return name in self._functions

    def __len__(self) -> int:
        return len(self._functions)

    @property
    def names(self) -> list[str]:
        return list(self._functions)

    def add(
        self,
        name: str,
        func: Callable[..., Any],
        description: str,
        parameters: dict[str, Any] | None = None,
    ) -> None:
        """Register ``func`` under ``name`` (replacing any previous function of that name)."""
        self._functions[name] = RegisteredFunction(
            name=name,
            description=description,
            parameters=parameters or dict(EMPTY_PARAMETERS),
            func=func,
        )

    def register(
        self,
        description: str,
        parameters: dict[str, Any] | None = None,
        name: str | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator form of :meth:`add`."""

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add(name or func.__name__, func, description, parameters)
            return func

        return decorator

    def tool_schemas(self) -> list[dict[str, Any]]:
        """The ``tools`` argument for ``chat.completions.create``."""
        return [fn.schema() for fn in self._functions.values()]

    def call(self, name: str, arguments: str | dict[str, Any] | None) -> FunctionResult:
        """Run a function by name. ``arguments`` is the JSON string produced by the model.

        Errors (unknown function, bad JSON, exceptions) are turned into a result describing
        the error, so the model can recover instead of crashing the conversation.
        """
        registered = self._functions.get(name)
        if registered is None:
            return FunctionResult(content=json.dumps({"error": f"Unknown function: {name}"}))
        try:
            if isinstance(arguments, dict):
                kwargs = arguments
            else:
                kwargs = json.loads(arguments) if arguments and arguments.strip() else {}
            if not isinstance(kwargs, dict):
                raise ValueError("arguments must be a JSON object")
        except ValueError as exc:
            return FunctionResult(content=json.dumps({"error": f"Invalid arguments: {exc}"}))
        try:
            result = registered.func(**kwargs)
        except Exception as exc:
            logger.exception("Function %s failed", name)
            return FunctionResult(content=json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return _normalize(result)


def _normalize(result: FunctionResult | str | dict[str, Any] | None) -> FunctionResult:
    if isinstance(result, FunctionResult):
        return result
    if isinstance(result, str):
        return FunctionResult(content=result)
    return FunctionResult(content=json.dumps(result))


# --- Built-in functions -------------------------------------------------------------------


def get_current_weather(location: str, unit: str = "celsius") -> FunctionResult:
    """Demo function: returns canned weather data (no weather API is wired in yet)."""
    weather = {
        "location": location,
        "temperature": "22" if unit == "celsius" else "72",
        "unit": unit,
        "forecast": ["sunny", "windy"],
        "note": "demo data",
    }
    return FunctionResult(content=json.dumps(weather))


def goodbye(bye: str = "Goodbye!") -> FunctionResult:
    """Ends the session after the farewell has been spoken."""
    return FunctionResult(content=bye, action="shutdown", needs_followup=False)


def change_language(language: str) -> FunctionResult:
    """Switches the speaking language (ISO 639-1 code)."""
    language = language.strip().lower()
    return FunctionResult(
        content=json.dumps({"language": language, "status": "changed"}),
        action="change_language",
        action_args={"language": language},
    )


def default_registry() -> FunctionRegistry:
    """A registry with the built-in functions."""
    registry = FunctionRegistry()
    registry.add(
        "get_current_weather",
        get_current_weather,
        "Get the current weather in a given location",
        {
            "type": "object",
            "properties": {
                "location": {
                    "type": "string",
                    "description": "The city and state, e.g. San Francisco, CA",
                },
                "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]},
            },
            "required": ["location"],
        },
    )
    registry.add(
        "goodbye",
        goodbye,
        "Close the discussion and shut the assistant down when the user says goodbye",
        {
            "type": "object",
            "properties": {
                "bye": {"type": "string", "description": "The goodbye sentence to say"},
            },
        },
    )
    registry.add(
        "change_language",
        change_language,
        "Change the language the assistant speaks and listens in",
        {
            "type": "object",
            "properties": {
                "language": {
                    "type": "string",
                    "description": "Two-letter ISO 639-1 language code, e.g. en, fr, de",
                },
            },
            "required": ["language"],
        },
    )
    return registry
