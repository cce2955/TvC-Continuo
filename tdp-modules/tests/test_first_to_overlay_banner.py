from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_first_to_banner_draws_and_reuses_surface(monkeypatch):
    import pygame
    from tvcgui.features.overlay import hud_renderer

    pygame.font.init()
    monkeypatch.setattr(hud_renderer, "_first_to_payload", {
        "winner": "P1",
        "target": 3,
        "counts": {"P1": 3, "P2": 1},
    })
    monkeypatch.setattr(hud_renderer, "_first_to_banner_key", None)
    monkeypatch.setattr(hud_renderer, "_first_to_banner_surface", None)
    screen = pygame.Surface((1280, 720), pygame.SRCALPHA)

    hud_renderer._draw_first_to_banner(screen, 1.0)
    first_surface = hud_renderer._first_to_banner_surface
    assert first_surface is not None
    assert screen.get_bounding_rect(min_alpha=1).width > 0
    hud_renderer._draw_first_to_banner(screen, 1.0)
    assert hud_renderer._first_to_banner_surface is first_surface
