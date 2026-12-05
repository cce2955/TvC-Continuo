"""One shared HUD Settings click bridge for Dashboard and Visuals."""
class HudSettingsInput:
    def __init__(self):
        self._down = False
        self._consumed = False

    def frame_mouse(self, *, button_rect, mouse_pos, left_pressed, event_pos=None,
                    modal_active=False):
        """Return (open_requested, consume_click), without UI or I/O.

        Prefer the frame-start click (including short event-only presses),
        fall back to the current mouse edge, and suppress duplicate held clicks.
        """
        pressed = bool(left_pressed)
        was_down = self._down
        self._down = pressed
        if not pressed:
            self._consumed = False
        if modal_active:
            return False, False
        if pressed and self._consumed:
            return False, True
        new_event = event_pos is not None and (not pressed or not was_down)
        pos = event_pos if new_event else (mouse_pos if pressed and not was_down else None)
        if (pos is not None and button_rect.width > 0 and button_rect.height > 0
                and button_rect.collidepoint(pos)):
            self._consumed = pressed
            return True, True
        return False, False
