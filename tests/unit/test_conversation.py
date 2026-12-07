import json

from fakes import FakeOpenAI, text_chunks, tool_call_chunks

from realjarvis.conversation import Conversation
from realjarvis.functions import FunctionRegistry, FunctionResult, default_registry


def make_conversation(responses, registry=None, **kwargs):
    client = FakeOpenAI(chat_responses=responses)
    conversation = Conversation(
        client,
        "test-model",
        default_registry() if registry is None else registry,
        "You are a test.",
        **kwargs,
    )
    return conversation, client


def test_plain_answer_is_streamed_sentence_by_sentence():
    conversation, client = make_conversation([text_chunks("Hello! I am Jarvis. Ready")])
    spoken = []
    turn = conversation.respond("Hi", on_sentence=spoken.append)

    assert spoken == ["Hello!", "I am Jarvis.", "Ready"]
    assert turn.text == "Hello! I am Jarvis. Ready"
    assert turn.tool_calls == []
    assert conversation.messages == [
        {"role": "system", "content": "You are a test."},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello! I am Jarvis. Ready"},
    ]
    request = client.completions.calls[0]
    assert request["model"] == "test-model"
    assert request["stream"] is True
    assert {t["function"]["name"] for t in request["tools"]} == {
        "get_current_weather",
        "goodbye",
        "change_language",
    }


def test_history_is_kept_between_turns():
    conversation, client = make_conversation([text_chunks("One."), text_chunks("Two.")])
    conversation.respond("first")
    conversation.respond("second")
    second_request = client.completions.calls[1]["messages"]
    assert [m["role"] for m in second_request] == ["system", "user", "assistant", "user"]
    conversation.reset()
    assert conversation.messages == [{"role": "system", "content": "You are a test."}]


def test_tool_call_is_executed_and_result_sent_back():
    conversation, client = make_conversation(
        [
            tool_call_chunks("get_current_weather", {"location": "Paris"}, call_id="call_42"),
            text_chunks("It is sunny in Paris."),
        ]
    )
    spoken = []
    turn = conversation.respond("Weather in Paris?", on_sentence=spoken.append)

    assert [c.name for c in turn.tool_calls] == ["get_current_weather"]
    assert json.loads(turn.tool_calls[0].arguments) == {"location": "Paris"}
    assert spoken == ["It is sunny in Paris."]

    followup = client.completions.calls[1]["messages"]
    assistant_msg, tool_msg = followup[-2], followup[-1]
    assert assistant_msg["tool_calls"][0]["id"] == "call_42"
    assert assistant_msg["tool_calls"][0]["function"]["name"] == "get_current_weather"
    assert tool_msg["role"] == "tool"
    assert tool_msg["tool_call_id"] == "call_42"
    assert json.loads(tool_msg["content"])["location"] == "Paris"
    assert conversation.messages[-1] == {"role": "assistant", "content": "It is sunny in Paris."}


def test_parallel_tool_calls():
    calls = tool_call_chunks("get_current_weather", {"location": "A"}, "c1", index=0)
    calls += tool_call_chunks("get_current_weather", {"location": "B"}, "c2", index=1)
    conversation, client = make_conversation([calls, text_chunks("Both sunny.")])
    turn = conversation.respond("Weather in A and B?")
    assert [c.id for c in turn.tool_calls] == ["c1", "c2"]
    tool_messages = [m for m in client.completions.calls[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["c1", "c2"]


def test_action_without_followup_ends_the_turn():
    conversation, client = make_conversation([tool_call_chunks("goodbye", {"bye": "Bye!"})])
    actions = []
    turn = conversation.respond("Goodbye Jarvis", on_action=actions.append)
    assert len(client.completions.calls) == 1
    assert [a.action for a in actions] == ["shutdown"]
    assert turn.function_results[0].content == "Bye!"


def test_unknown_tool_reports_error_to_model():
    conversation, _client = make_conversation(
        [tool_call_chunks("hack_the_planet", {}), text_chunks("I cannot do that.")]
    )
    turn = conversation.respond("Do it")
    assert "Unknown function" in turn.function_results[0].content
    assert turn.text == "I cannot do that."


def test_tool_rounds_are_bounded():
    registry = FunctionRegistry()
    registry.add("loop", lambda: FunctionResult(content="again"), "Loops")
    responses = [tool_call_chunks("loop", {}, f"c{i}") for i in range(3)]
    conversation, client = make_conversation(responses, registry=registry, max_tool_rounds=3)
    turn = conversation.respond("loop forever")
    assert len(client.completions.calls) == 3
    assert len(turn.tool_calls) == 3
    # history stays valid: every tool call has its tool answer
    assert conversation.messages[-1]["role"] == "tool"


def test_no_tools_argument_when_registry_empty():
    conversation, client = make_conversation([text_chunks("ok")], registry=FunctionRegistry())
    conversation.respond("hi")
    assert "tools" not in client.completions.calls[0]
