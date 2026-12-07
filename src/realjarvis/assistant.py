"""The assistant: wires microphone -> ASR -> LLM (+ tools) -> TTS -> speakers."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .asr import Transcriber
from .audio import Recorder
from .conversation import Conversation, TurnResult
from .functions import FunctionResult
from .text import VoiceCommand, detect_voice_command
from .tts import Player, Synthesizer

logger = logging.getLogger(__name__)

_STOP = object()


@dataclass
class AssistantState:
    """Flags displayed by the UI. Written by worker threads, read by the UI thread."""

    talking: bool = False  # the user is speaking (voice detected)
    thinking: bool = False  # waiting for the language model
    speaking: bool = False  # audio is playing
    muted: bool = False


class Assistant:
    """Runs the full speech-to-speech loop.

    Speech output is a two-stage pipeline (sentence -> synthesis -> playback) running in
    background threads, so the next sentence is synthesized while the current one plays.
    """

    def __init__(
        self,
        conversation: Conversation,
        transcriber: Transcriber,
        synthesizer: Synthesizer,
        player: Player,
        recorder: Recorder | None = None,
        echo: Callable[[str], None] | None = print,
    ) -> None:
        self.conversation = conversation
        self.transcriber = transcriber
        self.synthesizer = synthesizer
        self.player = player
        self.recorder = recorder
        self.echo = echo or (lambda _text: None)
        self.state = AssistantState()
        self.shutdown_requested = threading.Event()
        self._sentences: queue.Queue[object] = queue.Queue()
        self._audio: queue.Queue[object] = queue.Queue()
        self._threads: list[threading.Thread] = []

    # --- lifecycle --------------------------------------------------------------------------

    def start(self) -> None:
        """Start the speech output workers (and the listening loop if a recorder is set)."""
        self._spawn(self._synthesis_worker, "tts-synthesis")
        self._spawn(self._playback_worker, "tts-playback")
        if self.recorder is not None:
            self._spawn(self._listen_loop, "listener")

    def stop(self, timeout: float = 5.0) -> None:
        self.shutdown_requested.set()
        if self.recorder is not None:
            self.recorder.stop()
        self.player.stop()
        self._sentences.put(_STOP)
        self._audio.put(_STOP)
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout)

    def wait_until_idle(self) -> None:
        """Block until every queued sentence has been synthesized and played."""
        self._sentences.join()
        self._audio.join()

    def _spawn(self, target: Callable[[], None], name: str) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    # --- input ------------------------------------------------------------------------------

    def _listen_loop(self) -> None:
        assert self.recorder is not None
        try:
            for wav in self.recorder.utterances():
                if self.shutdown_requested.is_set():
                    break
                self.handle_utterance(wav)
        except Exception:
            logger.exception("Listening stopped because of an error")
            self.shutdown_requested.set()

    def handle_utterance(self, wav: bytes) -> TurnResult | None:
        """Transcribe one recorded utterance and answer it."""
        self.state.talking = False
        try:
            text = self.transcriber.transcribe(wav)
        except Exception:
            logger.exception("Transcription failed")
            return None
        if not text:
            return None
        return self.handle_text(text)

    def handle_text(self, text: str) -> TurnResult | None:
        """Answer a user sentence (from the ASR or typed in text mode)."""
        text = text.strip()
        if not text:
            return None
        self.echo(f"You: {text}")

        command = detect_voice_command(text)
        if command is VoiceCommand.MUTE:
            self.mute()
        elif command is VoiceCommand.UNMUTE:
            self.unmute()

        self.state.thinking = True
        try:
            turn = self.conversation.respond(
                text, on_sentence=self.say, on_action=self._handle_action
            )
        except Exception:
            logger.exception("Language model request failed")
            return None
        finally:
            self.state.thinking = False
        if turn.text:
            self.echo(f"Jarvis: {turn.text}")
        return turn

    def run_text_session(self, lines: Iterable[str]) -> None:
        """Text mode: answer each line until input ends or a shutdown is requested."""
        for line in lines:
            self.handle_text(line)
            self.wait_until_idle()
            if self.shutdown_requested.is_set():
                break

    # --- output -----------------------------------------------------------------------------

    def say(self, sentence: str) -> None:
        """Queue a sentence for speech (dropped while muted)."""
        if not self.state.muted and sentence.strip():
            self._sentences.put(sentence)

    def mute(self) -> None:
        """Stop talking now and drop pending speech until :meth:`unmute`."""
        self.state.muted = True
        _drain(self._sentences)
        _drain(self._audio)
        self.player.stop()

    def unmute(self) -> None:
        self.state.muted = False

    def change_language(self, language: str) -> None:
        if self.synthesizer.set_language(language):
            self.transcriber.language = language
            logger.info("Language changed to %s", language)

    def _handle_action(self, result: FunctionResult) -> None:
        if result.action == "shutdown":
            self.say(result.content)
            self.shutdown_requested.set()
        elif result.action == "change_language":
            self.change_language(str(result.action_args.get("language", "")))
        else:
            logger.warning("Unknown action requested by a function: %s", result.action)

    def _synthesis_worker(self) -> None:
        while True:
            sentence = self._sentences.get()
            try:
                if sentence is _STOP:
                    return
                if self.state.muted:
                    continue
                audio = self.synthesizer.synthesize(str(sentence))
                if audio and not self.state.muted:
                    self._audio.put(audio)
            except Exception:
                logger.exception("Speech synthesis failed")
            finally:
                self._sentences.task_done()

    def _playback_worker(self) -> None:
        while True:
            audio = self._audio.get()
            try:
                if audio is _STOP:
                    return
                if self.state.muted:
                    continue
                self.state.speaking = True
                self.player.play(audio)  # type: ignore[arg-type]
            except Exception:
                logger.exception("Audio playback failed")
            finally:
                self.state.speaking = False
                self._audio.task_done()


def _drain(q: queue.Queue[object]) -> None:
    while True:
        try:
            item = q.get_nowait()
        except queue.Empty:
            return
        q.task_done()
        if item is _STOP:  # keep shutdown markers
            q.put(item)
            return
