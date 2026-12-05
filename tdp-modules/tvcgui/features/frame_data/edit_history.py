"""Scoped, verified frame-data edit journal; no background memory writes."""
from contextvars import ContextVar
from dataclasses import dataclass
from copy import deepcopy

_active = ContextVar('continuo_fd_edit', default=None)

@dataclass
class Edit:
    owner: object
    move: dict
    snapshot: dict
    dirty: dict
    writes: list
    portable: object = None


def exact(read, addr, n):
    b = read(addr, n)
    if b is None or len(b) != n:
        raise ValueError(f'Cannot verify memory at 0x{addr:08X}')
    return bytes(b)


def capture_write(read, write, addr, data):
    """Called by Dolphin transport only for a scoped editor write."""
    tx = _active.get()
    if tx is None:
        return write(addr, data)
    data = bytes(data)
    if not data:
        return False
    before = exact(read, addr, len(data))
    if before == data:
        return True
    result = write(addr, data)
    after = exact(read, addr, len(data))
    if after != before:
        tx.writes.append((int(addr), before, after))
    return bool(result and after == data)


class EditHistory:
    def __init__(self):
        self.entries = []

    def call(self, owner, move, dirty, fn, *args, portable=None, **kwargs):
        if _active.get() is not None:
            raise ValueError('Another frame-data edit is in progress')
        tx = Edit(owner, move, deepcopy(move), dict(dirty), [], portable)
        token = _active.set(tx)
        try:
            return fn(*args, **kwargs)
        finally:
            _active.reset(token)
            if tx.writes:
                self.entries.append(tx)

    def restore(self, owner, read, write, *, all_edits=False):
        """Preflight every byte, even when several edits overlap. Never guess defaults.

        Compensation on transport failure is best effort; history is retained on failure.
        """
        if not self.entries:
            return []
        edits = self.entries[:] if all_edits else self.entries[-1:]
        if any(e.owner != owner for e in edits):
            raise ValueError('The game or fighter context changed. Reopen Frame Data; no restoration attempted.')
        expected, target = {}, {}
        for edit in reversed(edits):
            for addr, before, after in reversed(edit.writes):
                for i, (old, new) in enumerate(zip(before, after)):
                    a = addr + i
                    if a in target and target[a] != new:
                        raise ValueError('Overlapping edits no longer form a consistent history.')
                    expected.setdefault(a, new)
                    target[a] = old
        ranges = []
        for a in sorted(expected):
            if not ranges or a != ranges[-1][-1] + 1:
                ranges.append([])
            ranges[-1].append(a)
        plan = [(r[0], bytes(expected[a] for a in r), bytes(target[a] for a in r)) for r in ranges]
        for addr, before, after in plan:
            if exact(read, addr, len(before)) != before:
                raise ValueError(f'Memory changed at 0x{addr:08X}; restoration blocked, no writes made.')
        attempted = []
        try:
            for addr, before, after in plan:
                if before == after:
                    continue
                if exact(read, addr, len(before)) != before:
                    raise ValueError('Memory changed during restoration')
                attempted.append((addr, before, after))
                if not write(addr, after) or exact(read, addr, len(after)) != after:
                    raise ValueError(f'Restore failed at 0x{addr:08X}')
        except Exception as exc:
            safe = True
            for addr, before, after in reversed(attempted):
                try:
                    now = exact(read, addr, len(before))
                    if now == before:
                        continue
                    if now != after or not write(addr, before) or exact(read, addr, len(before)) != before:
                        safe = False
                except Exception:
                    safe = False
            raise ValueError(f'{exc}. History retained. ' + ('Prior changes preserved.' if safe else 'Memory may be partially restored; restart the game before further edits.')) from exc
        for edit in reversed(edits):
            edit.move.clear()
            edit.move.update(deepcopy(edit.snapshot))
        del self.entries[-len(edits):]
        return edits


def tracked_call(window, move, fn, *args, **kwargs):
    """Older workbenches using the shared mixin retain their existing behavior."""
    handler = getattr(window, '_tracked_call', None)
    if handler is None:
        return fn(*args, **kwargs)
    return handler(move, fn, *args, **kwargs)

# Window-independent, process-session history. Context keys include live actor/table/PID.
SESSION_HISTORIES = {}
def session_history(owner):
    return SESSION_HISTORIES.setdefault(owner, EditHistory())
