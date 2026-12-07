from types import SimpleNamespace

from fakes import FakeElevenLabs, FakeOpenAI

from realjarvis.asr import OpenAITranscriber
from realjarvis.cli import build_synthesizer, build_transcriber
from realjarvis.config import Config
from realjarvis.tts import ElevenLabsSynthesizer, GTTSSynthesizer, SilentSynthesizer


def test_openai_transcriber_sends_wav_and_language():
    client = FakeOpenAI(transcriptions=["  hello there  "])
    transcriber = OpenAITranscriber(client, "whisper-1", language="en")
    assert transcriber.transcribe(b"RIFF...") == "hello there"
    call = client.transcriptions.calls[0]
    assert call["model"] == "whisper-1"
    assert call["language"] == "en"
    assert call["file"][0] == "speech.wav"
    assert call["file"][1] == b"RIFF..."


def test_openai_transcriber_accepts_plain_text_response():
    client = SimpleNamespace(
        audio=SimpleNamespace(transcriptions=SimpleNamespace(create=lambda **_: "text"))
    )
    assert OpenAITranscriber(client).transcribe(b"") == "text"


def test_elevenlabs_synthesizer_joins_stream():
    fake = FakeElevenLabs()
    synth = ElevenLabsSynthesizer("key", "voice-1", "model-x", client=fake)
    assert synth.synthesize("Hi") == b"MP3:Hi"
    assert fake.calls[0]["voice_id"] == "voice-1"
    assert fake.calls[0]["model_id"] == "model-x"
    assert synth.set_language("fr") is True


def test_gtts_language_switch_validates_code():
    synth = GTTSSynthesizer("en")
    assert synth.set_language("fr") is True
    assert synth.language == "fr"
    assert synth.set_language("klingon") is False
    assert synth.language == "fr"


def test_build_synthesizer_falls_back_to_gtts_without_elevenlabs_key():
    assert isinstance(build_synthesizer(Config(tts_backend="elevenlabs")), GTTSSynthesizer)
    assert isinstance(build_synthesizer(Config(tts_backend="none")), SilentSynthesizer)
    synth = build_synthesizer(Config(tts_backend="elevenlabs", elevenlabs_api_key="k"))
    assert isinstance(synth, ElevenLabsSynthesizer)


def test_build_transcriber_uses_configured_model():
    transcriber = build_transcriber(Config(transcription_model="whisper-1", language="fr"), "c")
    assert isinstance(transcriber, OpenAITranscriber)
    assert transcriber.model == "whisper-1"
    assert transcriber.language == "fr"
