import io

import pytest
from fakes import FakeOpenAI, text_chunks

from realjarvis import cli


def test_print_config_masks_keys(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-very-secret")
    assert cli.main(["--print-config"]) == 0
    out = capsys.readouterr().out
    assert "openai_api_key = '<set>'" in out
    assert "sk-very-secret" not in out


def test_missing_api_key_exits_with_error(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda _path: cli.Config())
    assert cli.main(["--text"]) == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_invalid_config_file(tmp_path, capsys):
    path = tmp_path / "bad.toml"
    path.write_text('tts_backend = "robot"\n', encoding="utf-8")
    assert cli.main(["--config", str(path), "--print-config"]) == 2
    assert "tts_backend" in capsys.readouterr().err


def test_text_mode_session(monkeypatch, capsys, tmp_path):
    """Run the real entry point in text mode with a fake OpenAI client and no voice."""
    import openai

    fake = FakeOpenAI(chat_responses=[text_chunks("Hello, I am Jarvis.")])
    monkeypatch.setattr(openai, "OpenAI", lambda **_kwargs: fake)
    config = tmp_path / "realjarvis.toml"
    config.write_text('tts_backend = "none"\nopenai_api_key = "test"\n', encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO("Hi Jarvis\n"))

    assert cli.main(["--config", str(config), "--text"]) == 0
    out = capsys.readouterr().out
    assert "You: Hi Jarvis" in out
    assert "Jarvis: Hello, I am Jarvis." in out
    assert fake.completions.calls[0]["messages"][-1]["content"] == "Hi Jarvis"


def test_version(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "realjarvis" in capsys.readouterr().out
