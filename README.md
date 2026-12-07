# RealJarvis

[![CI](https://github.com/gabrielcdb/RealJarvis/actions/workflows/ci.yml/badge.svg)](https://github.com/gabrielcdb/RealJarvis/actions/workflows/ci.yml)

A working **speech-to-speech AI assistant** that listens to you, thinks with an OpenAI GPT
model, answers out loud, and can perform real actions through function (tool) calling.

```
microphone -> voice activity detection -> speech recognition (Whisper / gpt-4o-transcribe)
           -> GPT chat with tool calling -> sentence streaming -> text to speech (ElevenLabs / gTTS / pyttsx3) -> speakers
```

![Indicator window: idle and listening (left), speaking and thinking (right)](docs/screenshot.png)

The window shows what Jarvis is doing: a **cyan** pulsing ring while idle, a fast **orange**
ring while it speaks, a **pink** core while it is thinking, and a bottom dot that turns
**green** while your voice is detected (grey when muted).

Original demo (2023 Twitch VOD, may have expired): https://www.twitch.tv/videos/1861749404

> **Cost warning:** every sentence you say is sent to the OpenAI API (transcription and chat)
> and every answer to ElevenLabs if you use it. Set usage limits on your API keys and keep an
> eye on your bills. See the [disclaimer](#disclaimer).

## Features

- **Hands-free conversation**: speak, Jarvis answers by voice. Answers are streamed and spoken
  sentence by sentence, so speech starts before the model has finished writing.
- **Tool calling**: the model can call Python functions registered in a `FunctionRegistry`.
  Built in:
  - `goodbye` - say goodbye and close the assistant,
  - `change_language` - switch the speaking/listening language,
  - `get_current_weather` - demo function returning canned data (shows how to plug in a real API).
- **Voice commands**: say "quiet" / "shut up" / "silence" to mute Jarvis instantly, and
  "Jarvis" / "speak" / "unmute" to let it talk again.
- **Many languages**: Whisper understands ~100 languages, GPT answers in most of them, and the
  ElevenLabs multilingual model / gTTS speak them.
- **Pluggable backends**:
  - speech recognition: OpenAI transcription API (`gpt-4o-mini-transcribe`, `whisper-1`, ...)
    or a local [openai-whisper](https://github.com/openai/whisper) model,
  - text to speech: ElevenLabs (best quality, paid), gTTS (free, online), pyttsx3 (offline) or
    none (text only),
  - microphone: built-in energy-based voice activity detection (`sounddevice`), or Julius
    `adintool` if you have it installed.
- **Text mode** (`--text`) to chat by keyboard, handy without a microphone.

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/gabrielcdb/RealJarvis.git
cd RealJarvis
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e .
```

Optional extras:

```bash
pip install -e .[offline-tts]   # pyttsx3 system voices
pip install -e .[local-asr]     # local Whisper model (downloads PyTorch, large)
```

On Linux, `sounddevice` needs PortAudio (`sudo apt install libportaudio2`).

## API keys

| Service | Needed for | Get one |
| --- | --- | --- |
| OpenAI | chat + transcription (required) | https://platform.openai.com/api-keys |
| ElevenLabs | high quality voice (optional, falls back to gTTS) | https://elevenlabs.io/app/settings/api-keys |

Keep them secret and never commit them. The recommended way is environment variables:

```bash
export OPENAI_API_KEY="sk-..."          # PowerShell: $env:OPENAI_API_KEY = "sk-..."
export ELEVENLABS_API_KEY="..."
```

You can also put them in `realjarvis.toml` (see below), which is gitignored.
RealJarvis never asks for keys interactively nor writes them to disk.

## Usage

```bash
realjarvis               # listen on the microphone, show the indicator window
realjarvis --no-ui       # same without the window (Ctrl+C to quit)
realjarvis --text        # type instead of speaking
realjarvis --print-config
python -m realjarvis     # equivalent to `realjarvis`
```

Then just talk. Say "goodbye" to end the session, "quiet" to mute Jarvis, "Jarvis" to unmute
it, or ask it to "speak French from now on".

## Configuration

Settings are read from (later wins): built-in defaults, a TOML file, environment variables.
The TOML file is looked up at `$REALJARVIS_CONFIG`, `./realjarvis.toml`, then
`<user config dir>/realjarvis/config.toml`, or given with `--config path`.
Copy [`realjarvis.example.toml`](realjarvis.example.toml) to `realjarvis.toml` to start.

| Setting | Default | Description |
| --- | --- | --- |
| `llm_model` | `gpt-5.4-mini` | Any OpenAI chat model supporting tool calling |
| `system_prompt` | Jarvis persona | System message of the conversation |
| `asr_backend` | `openai` | `openai` or `local-whisper` |
| `transcription_model` | `gpt-4o-mini-transcribe` | e.g. `whisper-1`, `gpt-4o-transcribe` |
| `language` | `en` | Spoken language (ISO 639-1) |
| `tts_backend` | `elevenlabs` | `elevenlabs`, `gtts`, `pyttsx3` or `none` |
| `elevenlabs_voice_id` | `TxGEqnHWrfWFTfGW9XjX` | Any voice of your ElevenLabs library |
| `elevenlabs_model_id` | `eleven_multilingual_v2` | ElevenLabs model |
| `recorder` | `sounddevice` | `sounddevice` or `adintool` |
| `vad_threshold` | `500` | Microphone level counted as voice; raise it in a noisy room |
| `silence_ms` | `800` | Silence that ends an utterance |
| `show_ui` | `true` | Show the indicator window |

Environment overrides: `OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, `REALJARVIS_LLM_MODEL`,
`REALJARVIS_ASR_BACKEND`, `REALJARVIS_TTS_BACKEND`, `REALJARVIS_LANGUAGE`.

### Using Julius adintool (optional)

The first version shipped a Windows `adintool.exe` binary to segment speech from the
microphone. It is no longer bundled: the default recorder does voice activity detection in
Python. If you prefer adintool, install [Julius](https://github.com/julius-speech/julius),
make sure `adintool` is on your `PATH` (or set `adintool_path`) and set `recorder = "adintool"`.

## Adding your own functions

```python
from realjarvis.functions import FunctionResult, default_registry

registry = default_registry()


@registry.register(
    description="Open a web page in the default browser",
    parameters={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
)
def open_page(url: str) -> FunctionResult:
    import webbrowser

    webbrowser.open(url)
    return FunctionResult(content=f"Opened {url}")
```

The returned `content` goes back to the model, which then tells the user what happened.
A result can also carry an `action` handled by the assistant itself (`"shutdown"`,
`"change_language"`), and `needs_followup=False` to skip the model's comment.
Pass your registry to `realjarvis.cli.build_assistant(config, registry=registry)`.

## Project structure

```
src/realjarvis/
  cli.py           command line entry point, builds the assistant from the config
  config.py        dataclass config: defaults <- TOML file <- environment variables
  assistant.py     orchestration: utterance -> transcription -> conversation -> speech queue
  conversation.py  chat history, streaming, tool-call loop (OpenAI chat completions)
  functions.py     FunctionRegistry and built-in functions
  text.py          sentence chunking for streaming TTS, voice command detection
  audio.py         WAV helpers, voice activity detection, sounddevice/adintool recorders
  asr.py           OpenAI transcription and local Whisper backends
  tts.py           ElevenLabs / gTTS / pyttsx3 synthesizers, pygame-ce audio player
  ui.py            pygame-ce indicator window
tests/
  unit/            pure logic: registry, config, conversation, text, audio, UI drawing
  integration/     full turns with faked OpenAI/ElevenLabs/microphone, CLI, headless window
```

Threads: a listener (microphone -> ASR -> LLM), a synthesis worker and a playback worker,
so the next sentence is synthesized while the current one is playing. The UI runs on the main
thread and only reads the shared `AssistantState`.

## Development and tests

```bash
pip install -e .[dev]
ruff check . && ruff format --check .
pytest
```

The test suite never touches the network, a microphone or speakers: OpenAI, ElevenLabs,
the recorder and the audio player are replaced by fakes (`tests/fakes.py`), and SDL runs with
dummy drivers. The integration test runs a full turn: fake audio -> fake transcription ->
fake LLM requesting a tool -> function executed -> fake LLM answer -> ElevenLabs synthesizer
(fake client) -> fake speakers. Tests that would need real hardware or API keys must be
marked `@pytest.mark.hardware`; they are deselected by default (`pytest -m hardware`).

## Limitations

This experiment shows the potential of GPT as a functional voice assistant, with limitations:

1. It is an experiment, not a polished product.
2. It may not perform well in complex real-world scenarios. If it does, please share your results!
3. It is **quite expensive to run**: set and monitor limits on your OpenAI and ElevenLabs keys.
4. There is no echo cancellation: use headphones, or Jarvis may hear itself.

## Disclaimer

RealJarvis is an experimental application provided "as is", without any warranty, express or
implied. By using it you assume all risks associated with its use, including but not limited to
data loss, system failure or any other issue that may arise.

The developers and contributors accept no responsibility or liability for any loss, damage or
other consequence resulting from the use of this software. You are solely responsible for any
decisions and actions taken based on the information provided by RealJarvis.

**Using GPT models and ElevenLabs voices can be expensive because of token and character
usage.** By using this project you acknowledge that you are responsible for monitoring and
managing your own usage and the associated costs. Check your OpenAI and ElevenLabs usage
regularly and set up limits or alerts to prevent unexpected charges.

RealJarvis may generate content or take actions that do not comply with real-world practices
or legal requirements. It is your responsibility to make sure that any action or decision based
on its output complies with applicable laws, regulations and ethical standards.

## Acknowledgements

- [Julius](https://github.com/julius-speech/julius) and its
  [adintool](https://github.com/julius-speech/julius/tree/master/adintool) speech segmentation
  tool, used by the first version of the project.
- Akinobu Lee and Sei Ueno (Nagoya Institute of Technology), who introduced the author to speech
  recognition. An early version could use their lab ASR model, which is not public and has
  been removed from the code.

## License

[MIT](LICENSE)
