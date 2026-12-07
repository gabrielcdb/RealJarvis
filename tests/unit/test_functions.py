import json

from realjarvis.functions import (
    FunctionRegistry,
    FunctionResult,
    change_language,
    default_registry,
    get_current_weather,
    goodbye,
)


def test_add_and_schema():
    registry = FunctionRegistry()
    registry.add("ping", lambda: "pong", "Reply pong")
    assert "ping" in registry
    assert len(registry) == 1
    assert registry.tool_schemas() == [
        {
            "type": "function",
            "function": {
                "name": "ping",
                "description": "Reply pong",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]


def test_register_decorator_uses_function_name():
    registry = FunctionRegistry()

    @registry.register("Add two numbers", {"type": "object", "properties": {}})
    def add(a: int, b: int) -> FunctionResult:
        return FunctionResult(content=str(a + b))

    assert registry.names == ["add"]
    assert registry.call("add", '{"a": 2, "b": 3}').content == "5"
    assert add(1, 1).content == "2"  # decorator returns the original function


def test_call_accepts_dict_and_empty_arguments():
    registry = FunctionRegistry()
    registry.add("echo", lambda text="default": text, "Echo")
    assert registry.call("echo", {"text": "hi"}).content == "hi"
    assert registry.call("echo", "").content == "default"
    assert registry.call("echo", None).content == "default"


def test_call_normalizes_dict_results_to_json():
    registry = FunctionRegistry()
    registry.add("info", lambda: {"a": 1}, "Info")
    assert json.loads(registry.call("info", "{}").content) == {"a": 1}


def test_unknown_function_returns_error():
    result = FunctionRegistry().call("nope", "{}")
    assert "Unknown function" in json.loads(result.content)["error"]


def test_invalid_json_returns_error():
    registry = FunctionRegistry()
    registry.add("echo", lambda text: text, "Echo")
    assert "Invalid arguments" in registry.call("echo", "{not json").content
    assert "Invalid arguments" in registry.call("echo", "[1, 2]").content


def test_exceptions_are_reported_not_raised():
    registry = FunctionRegistry()

    def boom():
        raise RuntimeError("kaput")

    registry.add("boom", boom, "Fails")
    assert json.loads(registry.call("boom", "{}").content) == {"error": "RuntimeError: kaput"}
    # wrong argument names are reported too
    assert "TypeError" in registry.call("boom", '{"x": 1}').content


def test_builtin_weather():
    data = json.loads(get_current_weather("Paris").content)
    assert data["location"] == "Paris"
    assert data["unit"] == "celsius"
    assert json.loads(get_current_weather("NYC", "fahrenheit").content)["temperature"] == "72"


def test_builtin_goodbye_requests_shutdown_without_followup():
    result = goodbye("See you!")
    assert result.content == "See you!"
    assert result.action == "shutdown"
    assert result.needs_followup is False


def test_builtin_change_language():
    result = change_language(" FR ")
    assert result.action == "change_language"
    assert result.action_args == {"language": "fr"}


def test_default_registry_exposes_builtins():
    registry = default_registry()
    assert registry.names == ["get_current_weather", "goodbye", "change_language"]
    for schema in registry.tool_schemas():
        assert schema["type"] == "function"
        assert schema["function"]["parameters"]["type"] == "object"
