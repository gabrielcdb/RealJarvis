"""End-to-end turns with every external service faked.

fake microphone audio -> fake transcription -> fake LLM with a tool call -> function executed
-> fake LLM follow-up -> ElevenLabs synthesizer (fake client) -> fake speakers.
"""

import json
import threading

import numpy as np
from fakes import FakeElevenLabs, FakeOpenAI, FakePlayer, text_chunks, tool_call_chunks

from realjarvis.asr import OpenAITranscriber
from realjarvis.assistant import Assistant
from realjarvis.audio import pcm_to_wav
from realjarvis.conversation import Conversation
from realjarvis.functions import default_registry
from realjarvis.tts import ElevenLabsSynthesizer


def fake_utterance() -> bytes:
    t = np.arange(16000) / 16000
    return pcm_to_wav((np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16).tobytes())


class FakeRecorder:
    def __init__(self, utterances):
        self._utterances = list(utterances)
        self.done = threading.Event()
        self.stopped = False

    def utterances(self):
        yield from self._utterances
        self.done.set()

    def stop(self):
        self.stopped = True


def build(chat_responses, transcriptions, recorder=None):
    client = FakeOpenAI(chat_responses=chat_responses, transcriptions=transcriptions)
    eleven = FakeElevenLabs()
    player = FakePlayer()
    assistant = Assistant(
        Conversation(client, "gpt-test", default_registry(), "You are Jarvis."),
        OpenAITranscriber(client, "whisper-1", "en"),
        ElevenLabsSynthesizer("key", "voice", client=eleven),
        player,
        recorder=recorder,
        echo=None,
    )
    return assistant, client, eleven, player


def test_one_full_turn_with_tool_call():
    assistant, client, eleven, player = build(
        chat_responses=[
            tool_call_chunks("get_current_weather", {"location": "Tokyo", "unit": "celsius"}),
            text_chunks("It is 22 degrees and sunny in Tokyo. Enjoy!"),
        ],
        transcriptions=["What's the weather in Tokyo?"],
    )
    wav = fake_utterance()
    assistant.start()
    try:
        turn = assistant.handle_utterance(wav)
        assistant.wait_until_idle()
    finally:
        assistant.stop()

    # ASR received the recorded audio
    assert client.transcriptions.calls[0]["file"][1] == wav
    # the LLM saw the transcription and requested the tool
    first_request = client.completions.calls[0]["messages"]
    assert first_request[-1] == {"role": "user", "content": "What's the weather in Tokyo?"}
    assert turn is not None
    assert [c.name for c in turn.tool_calls] == ["get_current_weather"]
    # the function ran and its output went back to the LLM
    tool_message = client.completions.calls[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert json.loads(tool_message["content"])["location"] == "Tokyo"
    # the follow-up answer was synthesized sentence by sentence and played in order
    assert [c["text"] for c in eleven.calls] == ["It is 22 degrees and sunny in Tokyo.", "Enjoy!"]
    assert player.played == [b"MP3:It is 22 degrees and sunny in Tokyo.", b"MP3:Enjoy!"]


def test_listening_loop_and_goodbye_shutdown():
    recorder = FakeRecorder([fake_utterance()])
    assistant, client, _eleven, player = build(
        chat_responses=[tool_call_chunks("goodbye", {"bye": "Goodbye, sir."})],
        transcriptions=["Goodbye Jarvis"],
        recorder=recorder,
    )
    assistant.start()
    try:
        assert assistant.shutdown_requested.wait(5)
        assistant.wait_until_idle()
    finally:
        assistant.stop()
    assert recorder.done.is_set()
    assert recorder.stopped
    assert len(client.completions.calls) == 1  # no follow-up after goodbye
    assert player.played == [b"MP3:Goodbye, sir."]
