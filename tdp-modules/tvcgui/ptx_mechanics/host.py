"""Main-loop integration; no second hook, worker, or persisted armed settings."""
import time
from .controller import PtxController
from .selector import NATURAL
from .memory import Reject
from .resources import StandardResources
from .roll_resources import RollControls
from .roll_heal import HealSelector, ORIGINAL

from .soki_controls import SokiControls
from .soki_orb_bias import OrbBias, NATURAL as ORB_NATURAL

from .omotchama import Omotchama, NATURAL as CHAMA_NATURAL

class MechanicsHost:
    def __init__(self, read, write, attachment, emit=None, write_bytes=None):
        self.read, self.write, self.attachment = read, write, attachment
        self.write_bytes = write_bytes
        self.emit = emit or (lambda *a, **kw: None)
        self.controller = None
        self.resources = None
        self.roll = self.heal = None
        self.soki = self.orbs = self.chama = None
        self.token = None
        self.blocked_pid = None
        self.warning = ''
        self.visible = False
        self._next_discovery = 0.0

    def _dirty(self):
        c = self.controller
        return bool(c and (c.view()['patched'] or c.selector.locked or c.ammo.locked or (self.resources and self.resources.locked) or (self.roll and self.roll.locked) or (self.heal and (self.heal.locked or self.heal.current!=ORIGINAL)) or (self.soki and self.soki.locked) or (self.orbs and (self.orbs.locked or self.orbs.current!=ORB_NATURAL)) or (self.chama and (self.chama.locked or self.chama.current!=CHAMA_NATURAL))))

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

    def _write_bytes(self, addr, payload):
        self._check()
        if self.write_bytes is None: raise Reject("Native byte writer unavailable")
        return self.write_bytes(addr,payload)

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
            self.soki = self.orbs = self.chama = None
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
            self.soki = SokiControls(self._read,self._write,self.emit)
            self.orbs = OrbBias(self._read,self._write_bytes,self.emit)
            self.chama = Omotchama(self._read,self._write_bytes,self.emit)
        c = self.controller
        busy = bool(c.jobs.jobs or c.pending or c.scanner or self._dirty() or (self.resources and self.resources.jobs) or self.roll.jobs or self.heal.pending is not None or self.heal.scanner is not None or self.soki.jobs or self.orbs.pending is not None or self.orbs.scanner is not None or self.chama.pending is not None or self.chama.scanner is not None)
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
            self.soki.tick(s)
            has_chama=any(a['character_id']==28 for a in s['actors'])
            if self.chama.context is not None and (not has_chama or self.chama.identity(s)!=self.chama.context):
                self.chama.invalidate('Battle or fighters changed')
            if has_chama:self.chama.tick(s)
            has_soki=any(a["character_id"]==21 for a in s["actors"])
            if self.orbs.context is not None and (not has_soki or self.orbs.identity(s)!=self.orbs.context):
                self.orbs.invalidate("Battle or fighters changed")
            if has_soki:self.orbs.tick(s)
            has_roll=any(a['character_id']==19 for a in s['actors'])
            if self.heal.context is not None and (not has_roll or self.heal.identity(s)!=self.heal.context):
                self.heal.invalidate('Battle or fighters changed')
            if has_roll:
                # Prepare once per battle when Character Tools is open; no unsolicited writes.
                if self.visible and self.heal.context is None:self.heal.prepare(s)
                self.heal.tick(s)
        elif c.snapshot is None:
            self.roll.stop();self.soki.stop()
            if self.chama.context is not None:self.chama.invalidate('Battle ended')
            if self.orbs.context is not None:self.orbs.invalidate("Battle ended")
            if self.heal.context is not None:self.heal.invalidate('Battle ended')
        return self.view()

    def view(self):
        if self.controller:
            v=self.controller.view()
            v.update(fighters=[dict(slot=a['slot'],name=a['name'],active=a.get('point_flag')==1) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id'] in (4,19,20,21,22,28)], resources=self.resources.view(self.controller.snapshot) if self.resources else [], resource_locked=bool(self.resources and self.resources.locked), resource_active=bool(self.resources and self.resources.jobs))
            v['rolls']=[dict(slot=a['slot'],**a['roll'],jobs={kind:self.roll.jobs.get((a['slot'],kind),(None,None,False))[1:3] for kind in ('charge','puddles')}) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id']==19]
            v.update(roll_status=self.roll.status,heal_status=self.heal.status,heal_ready=self.heal.readiness(),heal_rate=self.heal.rate,heal_pending=self.heal.pending,heal_locked=self.heal.locked,roll_locked=self.roll.locked)
            v['sokis']=[dict(slot=a['slot'],souls=a['resource_raw']['4614'],outstanding=a['resource_raw']['4618'],transformed=bool(a['resource_raw']['45FC']&1),meter=a['meter'],jobs={kind:self.soki.jobs.get((a['slot'],kind),(None,None,False))[1:3] for kind in ('souls','floor')}) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id']==21]
            v.update(soki_status=self.soki.status,soki_locked=self.soki.locked,soki_combat=self.soki.combat_floor,orb_status=self.orbs.status,orb_weights=self.orbs.current,orb_pending=self.orbs.pending,orb_locked=self.orbs.locked)
            v['resource_locked'] |= self.roll.locked or self.heal.locked or self.soki.locked or self.orbs.locked
            v['resource_active'] |= bool(self.roll.jobs or self.heal.pending is not None or self.heal.scanner is not None or self.heal.current!=ORIGINAL)
            v['resource_active'] |= bool(self.soki.jobs or self.orbs.pending is not None or self.orbs.current!=ORB_NATURAL)
            v['chamas']=[dict(slot=a['slot'],summoned=a['resource_raw']['460C']!=0) for a in (self.controller.snapshot or {}).get('actors',[]) if a['character_id']==28]
            v.update(chama_status=self.chama.status,chama_pattern=self.chama.current,chama_pending=self.chama.pending,chama_locked=self.chama.locked,chama_training=bool((self.controller.snapshot or {}).get('mode')==11))
            v['resource_locked'] |= self.chama.locked
            v['resource_active'] |= bool(self.chama.pending is not None or self.chama.scanner is not None or self.chama.current!=CHAMA_NATURAL)
            return v
        return dict(chamas=[],chama_status="",chama_pattern=CHAMA_NATURAL,chama_pending=None,chama_locked=False,chama_training=False,sokis=[],soki_status='',soki_locked=False,soki_combat=False,orb_status='',orb_weights=ORB_NATURAL,orb_pending=None,orb_locked=False,rolls=[],roll_status='',heal_status='',heal_ready='',heal_rate=100,heal_pending=None,heal_locked=False,roll_locked=False,fresh=False, read_status='', fighters=[], slots=[], slot=None, ptx=None, bank_status={}, refills={}, choices=dict.fromkeys(('A','B'),NATURAL), pending=None, status=self.warning or 'Waiting for a verified Dolphin battle with PTX, Saki, Polimar, Roll, Soki or Yatterman-2', scanning=False, ammo_locked=False, selector_locked=False, patched=False, resources=[], resource_locked=False, resource_active=False)

    def command(self, op, *args):
        c = self.controller
        if c is None:
            raise Reject(self.warning or 'No validated mechanics attachment')
        self._check()
        if op in ('slot','ammo','reload','resource','roll','heal','soki','orb','chama') and not c.fresh:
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
        elif op == 'soki': self.soki.request(c.snapshot,*args)
        elif op == 'soki_off':
            key=tuple(args);self.soki.jobs.pop(key,None);self.soki.blocked.pop(key,None);self.soki.status='Resource hold off'
        elif op == 'soki_combat': self.soki.combat_floor=bool(args[0])
        elif op == 'chama': self.chama.request(c.snapshot,*args)
        elif op == 'orb': self.orbs.request(c.snapshot,*args)
        elif op == 'restore':
            if self.chama.current!=CHAMA_NATURAL and not self.chama.locked and c.snapshot is not None and not c.fresh:
                self.chama.cancel();self.chama.pending=CHAMA_NATURAL;self.chama.status='Restore queued; waiting for fresh sample'
            else:self.chama.stop(c.snapshot if c.fresh else None)
            self.soki.stop()
            if self.orbs.current!=ORB_NATURAL and not self.orbs.locked and c.snapshot is not None and not c.fresh:
                self.orbs.cancel();self.orbs.pending=ORB_NATURAL;self.orbs.status='Restore queued; waiting for fresh sample'
            else:self.orbs.stop(c.snapshot if c.fresh else None)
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
        if self.soki:
            resource_locked |= self.soki.locked;self.soki.stop()
        if self.orbs:
            try:
                if self.orbs.current!=ORB_NATURAL or self.orbs.locked:self._check()
                resource_locked |= not self.orbs.stop(c.snapshot if c and c.fresh else None,immediate=True)
            except Exception:resource_locked=True
        if self.chama:
            try:
                if self.chama.current!=CHAMA_NATURAL or self.chama.locked:self._check()
                resource_locked |= not self.chama.stop(c.snapshot if c and c.fresh else None,immediate=True)
            except Exception:resource_locked=True
        self.chama=None
        self.soki=self.orbs=None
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
