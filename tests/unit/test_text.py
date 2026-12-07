import pytest

from realjarvis.text import SentenceBuffer, VoiceCommand, detect_voice_command


def feed_all(tokens):
    buffer = SentenceBuffer()
    out = []
    for token in tokens:
        out.extend(buffer.feed(token))
    rest = buffer.flush()
    return out, rest


def test_splits_on_sentence_punctuation():
    out, rest = feed_all(["Hello th", "ere! How are", " you? I am", " fine"])
    assert out == ["Hello there!", "How are you?"]
    assert rest == "I am fine"


def test_waits_for_space_after_period_to_keep_decimals():
    out, rest = feed_all(["Pi is 3.", "14 roughly. Ok"])
    assert out == ["Pi is 3.14 roughly."]
    assert rest == "Ok"


def test_long_clause_is_split_at_comma():
    text = "This is a rather long clause that keeps going, and then more"
    out, rest = feed_all([text])
    assert out == ["This is a rather long clause that keeps going,"]
    assert rest == "and then more"


def test_short_clause_is_not_split_at_comma():
    out, rest = feed_all(["Yes, sir"])
    assert out == []
    assert rest == "Yes, sir"


def test_flush_empty():
    assert SentenceBuffer().flush() is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Quiet please", VoiceCommand.MUTE),
        ("Shut up!", VoiceCommand.MUTE),
        ("Jarvis, silence.", VoiceCommand.MUTE),
        ("Tais-toi", VoiceCommand.MUTE),
        ("Jarvis, are you there?", VoiceCommand.UNMUTE),
        ("You can speak again", VoiceCommand.UNMUTE),
        ("What's the weather like?", None),
        ("I was speaking about quietness", None),
    ],
)
def test_voice_commands(text, expected):
    assert detect_voice_command(text) is expected
