"""Animated status window (pygame-ce).

* Outer ring: cyan and slow while idle, orange and fast while Jarvis speaks.
* Pink core: Jarvis is thinking (waiting for the language model).
* Bottom dot: green while your voice is detected, red otherwise (grey when muted).
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

import pygame

from .assistant import AssistantState

SIZE = (400, 400)
CENTER = (200, 200)
BACKGROUND = (0, 0, 0)
CYAN = (0, 255, 255)
ORANGE = (255, 140, 0)
PINK = (255, 0, 124)
GREEN = (0, 255, 0)
RED = (255, 0, 0)
GREY = (90, 90, 90)


@dataclass(frozen=True)
class RingStyle:
    min_radius: int
    max_radius: int
    speed: float
    color: tuple[int, int, int]
    width: int


IDLE_RING = RingStyle(min_radius=60, max_radius=80, speed=5, color=CYAN, width=15)
SPEAKING_RING = RingStyle(min_radius=90, max_radius=100, speed=10, color=ORANGE, width=5)


def ring_radius(style: RingStyle, ticks_ms: int) -> int:
    """Radius of the pulsing ring at time ``ticks_ms`` (smooth sine between min and max)."""
    phase = (math.sin(ticks_ms * style.speed / 1000) + 1) / 2
    return int(style.min_radius + (style.max_radius - style.min_radius) * phase)


def draw(surface: pygame.Surface, state: AssistantState, ticks_ms: int) -> None:
    """Draw one frame of the indicator for ``state``."""
    surface.fill(BACKGROUND)
    style = SPEAKING_RING if state.speaking else IDLE_RING
    pygame.draw.circle(surface, style.color, CENTER, ring_radius(style, ticks_ms), style.width)
    if state.thinking:
        pygame.draw.circle(surface, PINK, CENTER, 40)
    dot = GREY if state.muted else GREEN if state.talking else RED
    pygame.draw.circle(surface, dot, (CENTER[0], SIZE[1] - 50), 25)


def run_window(
    state: AssistantState,
    stop: threading.Event,
    max_frames: int | None = None,
    fps: int = 60,
) -> None:
    """Show the indicator until the window is closed, ``stop`` is set or ``max_frames`` ran."""
    pygame.display.init()
    try:
        screen = pygame.display.set_mode(SIZE)
        pygame.display.set_caption("RealJarvis")
        clock = pygame.time.Clock()
        frames = 0
        while not stop.is_set() and (max_frames is None or frames < max_frames):
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    stop.set()
            draw(screen, state, pygame.time.get_ticks())
            pygame.display.flip()
            clock.tick(fps)
            frames += 1
    finally:
        pygame.display.quit()
