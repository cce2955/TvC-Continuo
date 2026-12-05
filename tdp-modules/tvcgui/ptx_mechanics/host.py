"""Main-loop integration; no second hook, worker, or persisted armed settings."""
import time
from .controller import PtxController
from .selector import NATURAL
from .memory import Reject
from .resources import StandardResources
from .roll_resources import RollControls
from .roll_heal import HealSelector, ORIGINAL

class MechanicsHost:
    def __init__(self, read, write, attachment, emit=None):
        self.read, self.write, self.attachment = read, write, attachment
        self.emit = emit or (lambda *a, **kw: None)
        self.controller = None
        self.resources = None
        self.roll = self.heal = None
        self.token = None
        self.blocked_pid = None
        self.warning = ''
        self.visible = False
        self._next_discovery = 0.0

    def _dirty(self):
        c = self.controller
        return bool(c and (c.view()['patched'] or c.selector.locked or c.ammo.locked or (self.resources and self.resources.locked) or (self.roll and self.roll.locked) or (self.heal and (self.heal.locked or self.heal.current!=ORIGINAL))))

    def _check(self):
        token = self.attachment()
        if not token or token != self.token:
            raise Reject('Dolphin attachment changed')

    def _read(self, addr, length):
        self._check()
        return self.read(addr, length)

    def _write(self, addr, value):
        self._check()
        return self.write(addr, value)

    def tick(self):
        c = self.controller
        # Always observe attachment transitions, even with the panel closed.
        # Idle discovery is read-only and throttled; armed jobs keep frame cadence.
        token = self.attachment()
        if token != self.token:
            if self._dirty():
                self.blocked_pid = self.token[0] if self.token else None
                self.warning = 'Previous attachment lost with uncertain writes. Restart Dolphin before using mechanics again.'
            self.controller = None
            self.resources = None
            self.roll = self.heal = None
            self.token = token
            self._next_discovery = 0.0
        if not token:
            return self.view()
        if self.blocked_pid is not None:
            if token[0] == self.blocked_pid:
                return self.view()
            self.blocked_pid = None
            self.warning = ''
        if self.controller is None:
            self.controller = PtxController(self._read, self._write, self.emit)
            self.resources = StandardResources(self._read, self._write, self.emit)
            self.roll = RollControls(self._read,self._write,self.emit)
            self.heal = HealSelector(self._read,self._write,self.emit)
        c = self.controller
        busy = bool(c.jobs.jobs or c.pending or c.scanner or self._dirty() or (self.resources and self.resources.jobs) or self.roll.jobs or self.heal.pending is not None or self.heal.scanner is not None)
        now = time.monotonic()
        if not self.visible and not busy and now < self._next_discovery:
            return self.view()
        self._next_discovery = now + 0.25
        c.tick()
        if self.resources and (c.fresh or c.snapshot is None):
            self.resources.tick(c.snapshot)
        if c.fresh:
            s=c.snapshot
            self.roll.tick(s)
            has_roll=any(a['character_id']==19 for a in s['actors'])
            if self.heal.context is not None and (not has_roll or self.heal.identity(s)!=self.heal.context):
                self.heal.invalidate('Battle or fighters changed')
            if has_roll:
                # Prepare once per battle when Character Tools is open; no unsolicited writes.
                if self.visible and self.heal.context is None:self.heal.prepare(s)
                self.heal.tick(s)
        elif c.snapshot is None:
            self.roll.stop()
            if self.heal.context is not None:self.heal.invalidate('Battle ended')
        return self.view()

    def view(self):
        if self.controller:
            v=self.controller.view()
            v.update(fighters=[dict(slot=a['slot'],name=a['name'],active=a.get('point_flag')==1) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id'] in (4,19,20,22)], resources=self.resources.view(self.controller.snapshot) if self.resources else [], resource_locked=bool(self.resources and self.resources.locked), resource_active=bool(self.resources and self.resources.jobs))
            v['rolls']=[dict(slot=a['slot'],**a['roll'],jobs={kind:self.roll.jobs.get((a['slot'],kind),(None,None,False))[1:3] for kind in ('charge','puddles')}) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id']==19]
            v.update(roll_status=self.roll.status,heal_status=self.heal.status,heal_ready=self.heal.readiness(),heal_rate=self.heal.rate,heal_pending=self.heal.pending,heal_locked=self.heal.locked,roll_locked=self.roll.locked)
            v['resource_locked'] |= self.roll.locked or self.heal.locked
            v['resource_active'] |= bool(self.roll.jobs or self.heal.pending is not None or self.heal.scanner is not None or self.heal.current!=ORIGINAL)
            return v
        return dict(rolls=[],roll_status='',heal_status='',heal_ready='',heal_rate=100,heal_pending=None,heal_locked=False,roll_locked=False,fresh=False, read_status='', fighters=[], slots=[], slot=None, ptx=None, bank_status={}, refills={}, choices=dict.fromkeys(('A','B'),NATURAL), pending=None, status=self.warning or 'Waiting for a verified Dolphin battle with PTX, Saki, Polimar or Roll', scanning=False, ammo_locked=False, selector_locked=False, patched=False, resources=[], resource_locked=False, resource_active=False)

    def command(self, op, *args):
        c = self.controller
        if c is None:
            raise Reject(self.warning or 'No validated mechanics attachment')
        self._check()
        if op in ('slot','ammo','reload','resource','roll','heal') and not c.fresh:
            raise Reject('Waiting for a fresh fighter sample')
        if op == 'slot': c.select_fighter(*args)
        elif op == 'ammo': c.request_ammo(*args)
        elif op == 'off': c.stop_bank(*args)
        elif op == 'reload': c.request_reload(*args)
        elif op == 'resource': self.resources.request(c.snapshot,*args)
        elif op == 'resource_off': self.resources.stop(*args)
        elif op == 'roll': self.roll.request(c.snapshot,*args)
        elif op == 'roll_off':
            key=tuple(args);self.roll.jobs.pop(key,None);self.roll.blocked.pop(key,None);self.roll.status='Auto-restore off'
        elif op == 'heal': self.heal.request(c.snapshot,*args)
        elif op == 'restore':
            c.stop_all()
            if self.resources:self.resources.clear()
            self.roll.stop()
            # A temporary sample gap must not discard an outstanding restore.
            if self.heal.current!=ORIGINAL and not self.heal.locked and c.snapshot is not None and not c.fresh:
                self.heal.cancel_scan();self.heal.pending=100;self.heal.status='Restore queued; waiting for fresh sample'
            else:self.heal.stop(c.snapshot if c.fresh else None)
        else: raise Reject('Unknown mechanics command')

    def close(self):
        c = self.controller
        self.controller = None
        resource_locked=bool(self.resources and self.resources.locked)
        if self.roll:
            resource_locked |= self.roll.locked
            self.roll.stop()
        if self.heal:
            try:
                if self.heal.current!=ORIGINAL or self.heal.locked:self._check()
                resource_locked |= not self.heal.stop(c.snapshot if c and c.fresh else None,immediate=True)
            except Exception:resource_locked=True
        self.roll=self.heal=None
        if self.resources:self.resources.clear()
        self.resources=None
        if resource_locked:
            if c:
                try:self._check();c.close()
                except Exception:pass
            return False
        if not c: return not bool(self.warning)
        if not (c.view()['patched'] or c.selector.locked or c.ammo.locked):
            c.jobs.clear(); return True
        try:
            self._check()
            return c.close()
        except Exception:
            return False
