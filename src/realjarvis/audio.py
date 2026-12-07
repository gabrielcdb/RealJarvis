"""Microphone capture and utterance segmentation.

Two recorders are available:

* :class:`SoundDeviceRecorder` (default) - pure Python, uses the ``sounddevice`` package and
  a simple energy-based voice activity detector (:class:`UtteranceSegmenter`).
* :class:`AdintoolRecorder` (optional) - uses ``adintool`` from the Julius speech recognition
  toolkit, which must be installed separately and found on the ``PATH`` (or configured with
  ``adintool_path``). It streams segmented speech over the "adinnet" socket protocol.

Both yield complete utterances as WAV bytes (16-bit mono PCM).
"""

from __future__ import annotations

import io
import logging
import queue
import shutil
import socket
import struct
import subprocess
import threading
import wave
from collections import deque
from collections.abc import Callable, Iterator
from typing import Protocol

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_WIDTH = 2  # bytes, int16
FRAME_MS = 30


def pcm_to_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw 16-bit mono PCM samples in a WAV container."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return out.getvalue()


def wav_to_pcm(data: bytes) -> tuple[bytes, int]:
    """Return ``(pcm_bytes, sample_rate)`` from WAV bytes."""
    with wave.open(io.BytesIO(data), "rb") as wav:
        return wav.readframes(wav.getnframes()), wav.getframerate()


def rms(frame: bytes) -> float:
    """Root mean square amplitude of an int16 PCM frame."""
    samples = np.frombuffer(frame, dtype=np.int16).astype(np.float64)
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples**2)))


class UtteranceSegmenter:
    """Energy-based voice activity detection over fixed-size PCM frames.

    Feed frames with :meth:`process`; it returns the PCM of a whole utterance once
    ``silence_ms`` of silence follows at least ``min_speech_ms`` of speech. A short pre-roll is
    kept so the first syllable is not cut off.
    """

    def __init__(
        self,
        threshold: float = 500,
        silence_ms: int = 800,
        min_speech_ms: int = 300,
        frame_ms: int = FRAME_MS,
        pre_roll_ms: int = 300,
    ) -> None:
        self.threshold = threshold
        self.silence_frames = max(1, silence_ms // frame_ms)
        self.min_speech_frames = max(1, min_speech_ms // frame_ms)
        self._pre_roll: deque[bytes] = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        self._frames: list[bytes] = []
        self._speech_frames = 0
        self._silent_run = 0
        self.in_speech = False

    def process(self, frame: bytes) -> bytes | None:
        loud = rms(frame) >= self.threshold
        if not self.in_speech:
            if loud:
                self.in_speech = True
                self._frames = [*self._pre_roll, frame]
                self._speech_frames = 1
                self._silent_run = 0
                self._pre_roll.clear()
            else:
                self._pre_roll.append(frame)
            return None

        self._frames.append(frame)
        if loud:
            self._speech_frames += 1
            self._silent_run = 0
            return None
        self._silent_run += 1
        if self._silent_run < self.silence_frames:
            return None

        self.in_speech = False
        frames, self._frames = self._frames, []
        if self._speech_frames < self.min_speech_frames:
            return None  # a click or a cough, not speech
        return b"".join(frames)


class Recorder(Protocol):
    def utterances(self) -> Iterator[bytes]:
        """Yield complete utterances as WAV bytes until :meth:`stop` is called."""
        ...

    def stop(self) -> None: ...


TalkingCallback = Callable[[bool], None]


class SoundDeviceRecorder:
    """Default microphone recorder based on ``sounddevice``."""

    def __init__(
        self,
        sample_rate: int = 16000,
        threshold: float = 500,
        silence_ms: int = 800,
        min_speech_ms: int = 300,
        on_talking: TalkingCallback | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.segmenter = UtteranceSegmenter(threshold, silence_ms, min_speech_ms)
        self.on_talking = on_talking or (lambda _talking: None)
        self._frames: queue.Queue[bytes] = queue.Queue()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def utterances(self) -> Iterator[bytes]:
        import sounddevice as sd  # imported lazily: needs PortAudio

        blocksize = self.sample_rate * FRAME_MS // 1000

        def callback(indata, _frames, _time, status) -> None:
            if status:
                logger.debug("Audio input status: %s", status)
            self._frames.put(bytes(indata))

        with sd.RawInputStream(
            samplerate=self.sample_rate,
            blocksize=blocksize,
            channels=1,
            dtype="int16",
            callback=callback,
        ):
            logger.info("Listening on the default microphone...")
            yield from self._segment()

    def _segment(self) -> Iterator[bytes]:
        while not self._stop.is_set():
            try:
                frame = self._frames.get(timeout=0.1)
            except queue.Empty:
                continue
            was_talking = self.segmenter.in_speech
            pcm = self.segmenter.process(frame)
            if self.segmenter.in_speech != was_talking:
                self.on_talking(self.segmenter.in_speech)
            if pcm is not None:
                yield pcm_to_wav(pcm, self.sample_rate)


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    """Receive exactly ``size`` bytes (``recv`` may return less)."""
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("adinnet connection closed")
        data += chunk
    return bytes(data)


def read_adinnet_segments(sock: socket.socket) -> Iterator[bytes]:
    """Parse the adinnet protocol: ``int32 length`` + PCM, a zero length ends a segment."""
    buffer = bytearray()
    while True:
        try:
            header = _recv_exact(sock, 4)
        except (ConnectionError, OSError):
            return
        (size,) = struct.unpack("=i", header)
        if size > 0:
            buffer += _recv_exact(sock, size)
        elif buffer:
            yield bytes(buffer)
            buffer.clear()


class AdintoolRecorder:
    """Optional recorder delegating speech segmentation to Julius ``adintool``."""

    def __init__(
        self,
        executable: str = "adintool",
        port: int = 5533,
        level: int = 1000,
        sample_rate: int = 16000,
    ) -> None:
        self.executable = executable
        self.port = port
        self.level = level
        self.sample_rate = sample_rate
        self._process: subprocess.Popen[bytes] | None = None
        self._server: socket.socket | None = None

    def stop(self) -> None:
        if self._process is not None:
            self._process.terminate()
        if self._server is not None:
            self._server.close()

    def utterances(self) -> Iterator[bytes]:
        path = shutil.which(self.executable)
        if path is None:
            raise FileNotFoundError(
                f"adintool not found ({self.executable!r}). Install Julius "
                "(https://github.com/julius-speech/julius) or use recorder = 'sounddevice'."
            )
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", self.port))
        self._server.listen(1)
        self._process = subprocess.Popen(
            [
                path,
                "-in",
                "mic",
                "-out",
                "adinnet",
                "-server",
                "127.0.0.1",
                "-port",
                str(self.port),
                "-cutsilence",
                "-nostrip",
                "-lv",
                str(self.level),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        client, _ = self._server.accept()
        logger.info("Listening through adintool...")
        with client:
            for pcm in read_adinnet_segments(client):
                yield pcm_to_wav(pcm, self.sample_rate)
