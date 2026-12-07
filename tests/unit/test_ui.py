import pygame

from realjarvis.assistant import AssistantState
from realjarvis.ui import CENTER, IDLE_RING, PINK, SIZE, SPEAKING_RING, draw, ring_radius


def test_ring_radius_stays_within_bounds():
    for style in (IDLE_RING, SPEAKING_RING):
        radii = [ring_radius(style, t) for t in range(0, 5000, 37)]
        assert min(radii) >= style.min_radius
        assert max(radii) <= style.max_radius


def test_draw_shows_thinking_core_and_talking_dot():
    surface = pygame.Surface(SIZE)
    draw(surface, AssistantState(thinking=True, talking=True), 0)
    assert tuple(surface.get_at(CENTER))[:3] == PINK
    assert tuple(surface.get_at((CENTER[0], SIZE[1] - 50)))[:3] == (0, 255, 0)

    draw(surface, AssistantState(muted=True), 0)
    assert tuple(surface.get_at(CENTER))[:3] == (0, 0, 0)
    assert tuple(surface.get_at((CENTER[0], SIZE[1] - 50)))[:3] == (90, 90, 90)
