from fakes import FakeOpenAI, FakePlayer, FakeSynthesizer, FakeTranscriber, text_chunks

from realjarvis.assistant import Assistant
from realjarvis.conversation import Conversation
from realjarvis.functions import FunctionResult, default_registry


def make_assistant(responses):
    client = FakeOpenAI(chat_responses=responses)
    conversation = Conversation(client, "m", default_registry(), "sys")
    synth, player = FakeSynthesizer(), FakePlayer()
    assistant = Assistant(conversation, FakeTranscriber([]), synth, player, echo=None)
    return assistant, synth, player


def test_answer_is_spoken():
    assistant, synth, player = make_assistant([text_chunks("Hello. Bye.")])
    assistant.start()
    try:
        assistant.handle_text("hi")
        assistant.wait_until_idle()
    finally:
        assistant.stop()
    assert synth.texts == ["Hello.", "Bye."]
    assert player.played == [b"Hello.", b"Bye."]
    assert not assistant.state.thinking


def test_mute_command_drops_speech_until_unmute():
    assistant, synth, player = make_assistant(
        [text_chunks("Okay, I'll be quiet."), text_chunks("I'm back.")]
    )
    assistant.start()
    try:
        assistant.handle_text("Quiet please")
        assistant.wait_until_idle()
        assert assistant.state.muted
        assert synth.texts == []
        assert player.stopped >= 1

        assistant.handle_text("Jarvis, are you there?")
        assistant.wait_until_idle()
        assert not assistant.state.muted
        assert synth.texts == ["I'm back."]
    finally:
        assistant.stop()


def test_empty_text_is_ignored():
    assistant, _synth, _player = make_assistant([])
    assert assistant.handle_text("   ") is None


def test_change_language_action_updates_tts_and_asr():
    assistant, synth, _player = make_assistant([])
    assistant._handle_action(
        FunctionResult(content="", action="change_language", action_args={"language": "de"})
    )
    assert synth.language == "de"
    assert assistant.transcriber.language == "de"


def test_llm_errors_do_not_crash():
    assistant, _synth, _player = make_assistant([])  # FakeOpenAI raises: no response left
    assert assistant.handle_text("hello") is None
    assert not assistant.state.thinking
