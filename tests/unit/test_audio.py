import socket
import struct

import numpy as np
import pytest

from realjarvis.audio import (
    AdintoolRecorder,
    SoundDeviceRecorder,
    UtteranceSegmenter,
    pcm_to_wav,
    read_adinnet_segments,
    rms,
    wav_to_pcm,
)

FRAME = 480  # 30 ms at 16 kHz


def tone(amplitude: int, samples: int = FRAME) -> bytes:
    return (np.ones(samples, dtype=np.int16) * amplitude).tobytes()


def test_wav_round_trip():
    pcm = tone(1000, 1600)
    wav = pcm_to_wav(pcm, 16000)
    assert wav[:4] == b"RIFF"
    assert wav_to_pcm(wav) == (pcm, 16000)


def test_rms():
    assert rms(b"") == 0.0
    assert rms(tone(0)) == 0.0
    assert rms(tone(-300)) == pytest.approx(300)


def test_segmenter_returns_utterance_after_silence():
    seg = UtteranceSegmenter(threshold=500, silence_ms=90, min_speech_ms=60, pre_roll_ms=60)
    outputs = [seg.process(tone(0)) for _ in range(5)]
    outputs += [seg.process(tone(2000)) for _ in range(4)]
    assert seg.in_speech
    outputs += [seg.process(tone(0)) for _ in range(3)]
    utterances = [o for o in outputs if o is not None]
    assert len(utterances) == 1
    # 2 pre-roll frames + 4 speech frames + 3 silent frames
    assert len(utterances[0]) == 9 * FRAME * 2
    assert not seg.in_speech


def test_segmenter_ignores_short_noise():
    seg = UtteranceSegmenter(threshold=500, silence_ms=60, min_speech_ms=150)
    outputs = [seg.process(tone(3000))] + [seg.process(tone(0)) for _ in range(3)]
    assert outputs == [None] * 4
    assert not seg.in_speech


def test_sounddevice_recorder_segments_queued_frames():
    talking = []
    recorder = SoundDeviceRecorder(
        threshold=500, silence_ms=60, min_speech_ms=30, on_talking=talking.append
    )
    for frame in [tone(0), tone(2000), tone(2000), tone(0), tone(0)]:
        recorder._frames.put(frame)
    utterance = next(recorder._segment())
    pcm, rate = wav_to_pcm(utterance)
    assert rate == 16000
    assert len(pcm) > 0
    assert talking == [True, False]


def test_adinnet_protocol_parsing():
    server, client = socket.socketpair()
    with server, client:
        for payload in (b"ab", b"cd", b"", b"ef", b""):
            client.sendall(struct.pack("=i", len(payload)) + payload)
        client.shutdown(socket.SHUT_WR)
        assert list(read_adinnet_segments(server)) == [b"abcd", b"ef"]


def test_adintool_missing_executable_is_reported():
    recorder = AdintoolRecorder(executable="definitely-not-adintool-xyz")
    with pytest.raises(FileNotFoundError, match="adintool"):
        next(recorder.utterances())
