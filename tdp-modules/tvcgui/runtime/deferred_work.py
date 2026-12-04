"""Coalesced background work for features that must not block the HUD."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

# CONTINUO_V213: only research checkpoint writers; live sample lanes are unchanged.
_RESEARCH_MISSION_INTERVALS = {
    "TvCProtectionWriter": 8.0,
    "TvCMeterProfileWriter": 9.0,
    "TvCRedHealthWriter": 10.0,
    "TvCAttackPropertyWriter": 11.0,
    "TvCReactionWriter": 12.0,
}
_research_mission_active = False


def set_research_mission_active(active: bool) -> None:
    global _research_mission_active
    _research_mission_active = bool(active)


class DeferredWorkLoop:
    """Run callbacks periodically or on request, with a minimum interval.

    Multiple requests can be coalesced into one callback. Worker exceptions are
    isolated so a background feature cannot stop the HUD loop.
    """

    def __init__(
        self,
        callback: Callable[[], None],
        *,
        interval: float = 0.25,
        name: str = "TvCDeferredWork",
    ) -> None:
        self._callback = callback
        self._interval = max(0.01, float(interval))
        self._mission_interval = _RESEARCH_MISSION_INTERVALS.get(name)
        self._created_at = time.monotonic()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def request(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        if self._mission_interval is not None:
            self._run_research()
            return
        next_allowed = 0.0
        while not self._stop.is_set():
            timeout = max(0.01, next_allowed - time.monotonic()) if next_allowed else self._interval
            self._wake.wait(timeout)
            self._wake.clear()
            if self._stop.is_set():
                break
            # A second request must not interrupt the minimum interval.
            # Shutdown alone may interrupt this wait. Requests during the
            # interval are coalesced into the next callback.
            remaining = next_allowed - time.monotonic()
            if remaining > 0 and self._stop.wait(remaining):
                break
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self._callback()
            except Exception:
                pass
            next_allowed = time.monotonic() + self._interval

    def _run_research(self) -> None:
        # Preserve normal request/periodic behavior outside missions. During
        # missions, stagger bounded checkpoints; never suppress observations.
        last_finished = None
        while not self._stop.is_set():
            active = _research_mission_active
            interval = max(self._interval, self._mission_interval) if active else self._interval
            reference = last_finished if last_finished is not None else (self._created_at if active else None)
            remaining = (reference + interval - time.monotonic()) if reference is not None else 0.0
            # Check mode changes during a cooldown without allowing requests
            # to bypass it. The stop event remains immediately interruptible.
            if remaining > 0:
                self._stop.wait(min(remaining, 0.25))
                continue
            if reference is None:
                self._wake.wait(self._interval)
                if self._stop.is_set():
                    break
                if _research_mission_active:
                    continue
            self._wake.clear()
            if self._stop.is_set():
                break
            # Recheck the policy just before beginning a checkpoint.
            if _research_mission_active:
                reference = last_finished if last_finished is not None else self._created_at
                if time.monotonic() < reference + max(self._interval, self._mission_interval):
                    continue
            try:
                self._callback()
            except Exception:
                pass
            last_finished = time.monotonic()

    def close(self, *, final_callback: Optional[Callable[[], None]] = None, timeout: float = 1.5) -> None:
        """Request shutdown, wait up to ``timeout``, then run final cleanup.

        A callback that exceeds the timeout can still be running when the final
        callback is invoked, so callers must coordinate any shared resources.
        """
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=max(0.0, float(timeout)))
        if final_callback is not None:
            try:
                final_callback()
            except Exception:
                pass
