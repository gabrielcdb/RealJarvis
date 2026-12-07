"""Shared test setup: headless SDL drivers and fake external services."""

import os

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


@pytest.fixture(autouse=True)
def _no_real_api_keys(monkeypatch):
    """Make sure no test can reach a real API with the developer's keys."""
    for name in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY", "REALJARVIS_CONFIG"):
        monkeypatch.delenv(name, raising=False)
