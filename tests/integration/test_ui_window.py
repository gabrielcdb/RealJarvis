import threading

from realjarvis.assistant import AssistantState
from realjarvis.ui import run_window


def test_window_runs_headless_for_a_few_frames():
    stop = threading.Event()
    run_window(AssistantState(speaking=True, thinking=True), stop, max_frames=5, fps=0)
    assert not stop.is_set()


def test_window_stops_when_event_set():
    stop = threading.Event()
    stop.set()
    run_window(AssistantState(), stop)  # returns immediately
