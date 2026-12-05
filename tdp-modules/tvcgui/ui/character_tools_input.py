"""Independent top-dock click bridge for the in-window Character Tools modal.

Supports both the default mouse-state path and opt-in SDL button events.
Does not depend on a Dolphin connection or a fresh fighter sample.
"""

class CharacterToolsInput:
    def __init__(self, panel):
        self.panel = panel
        self._down = False

    def frame_mouse(self, *, button_rect, mouse_pos, left_pressed, event_pos=None):
        """Return (owns_input, modal_click). Only one action per press.

        An explicit event wins over the polling edge. The opening press is
        consumed rather than being forwarded to a control inside the modal.
        """
        pressed = bool(left_pressed)
        was_down = self._down
        edge = pressed and not was_down
        self._down = pressed
        # The main loop may synthesize its edge one frame after this bridge
        # already saw it. Do not deliver that same held press twice.
        new_event = event_pos is not None and (not pressed or not was_down)
        pos = event_pos if new_event else (mouse_pos if edge else None)
        host = self.panel.host
        if host.visible:
            return True, pos
        if pos is not None and button_rect.collidepoint(pos):
            host.visible = True
            self.panel.notice = ''
            return True, None
        return False, None
