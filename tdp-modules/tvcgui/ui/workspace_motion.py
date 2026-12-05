"""Bounded, presentation-only transitions. No game state or SDL dependencies."""
from dataclasses import dataclass

DURATION_MS = 180
MAX_SHADE_PIXELS = 1_800_000


def ease(t):
    t = max(0.0, min(1.0, float(t)))
    return t*t*(3-2*t)


def shade_level(progress, peak=26):
    return max(0, round(peak*(1-ease(progress))))


def shade_rect(rect, progress, peak=26):
    """Return a bounded, allocation-free RGB subtract pass or None."""
    x,y,w,h = rect
    shade = shade_level(progress, peak)
    if w <= 0 or h <= 0 or w*h > MAX_SHADE_PIXELS or not shade:
        return None
    return ((shade,shade,shade), (x,y,w,h))


def rail_rect(bounds, sidebar):
    x,y,w,h = bounds
    if sidebar:
        return (x,y+5,3,max(1,h-10))
    return (x+5,y+h-3,max(1,w-10),2)


@dataclass(frozen=True)
class MotionFrame:
    rail: tuple
    progress: float = 1.0

    @property
    def header_shift(self):
        return round(6*(1-ease(self.progress)))

    @property
    def underline_fraction(self):
        return ease(self.progress)


class WorkspaceMotion:
    """One finite transition, interrupted safely by a new selection or resize."""
    def __init__(self, enabled=True):
        self.enabled = bool(enabled)
        self.key = None
        self.geometry = None
        self.origin = self.target = None
        self.started = 0
        self._last_layout = None
        self._settled = None

    def _sample(self, now):
        progress = min(1.0, max(0.0,(now-self.started)/DURATION_MS)) if self.enabled else 1.0
        if progress >= 1.0:
            if self._settled is None or self._settled.rail != self.target:
                self._settled = MotionFrame(self.target)
            return self._settled
        rail = tuple(round(a+(b-a)*ease(progress)) for a,b in zip(self.origin,self.target))
        return MotionFrame(rail,progress)

    def update(self, workspace, layout, now):
        if (layout is self._last_layout and workspace == self.key and
                self._settled is not None and (not self.enabled or now-self.started >= DURATION_MS)):
            return self._settled
        self._last_layout = layout
        target = rail_rect(layout.nav[workspace], bool(layout.left))
        geometry = (layout.left,tuple(layout.nav.values()))
        if self.key is None or geometry != self.geometry or not self.enabled:
            self.key, self.geometry = workspace, geometry
            self.origin = self.target = target
            self.started = now-DURATION_MS
            self._settled = None
        elif workspace != self.key:
            origin = self._sample(now).rail
            # Compact navigation can wrap to another row. Avoid sliding across
            # unrelated buttons in that case; the content entrance still runs.
            if not layout.left and origin[1] != target[1]:
                origin = target
            self.origin, self.target = origin, target
            self.key, self.started = workspace, now
            self._settled = None
        return self._sample(now)
