"""Opt-in observer of the existing realtime combat bulk read. No guest IO.
All samples are host-time observations, not frame-atomic or hit attribution.
"""
from collections import deque
import threading
import time
from .snapshot import decode_fighter, SLOT_INDEX, SnapshotError, u, valid_range
from tvcgui.core.constants import CHAR_NAMES, BAD_PTRS
from . import fields as F

_active = None
_registry = threading.Lock()
PERIOD = 1/60
WINDOW = 30.0


def current():
    return _active


def start(slot, base, cid, follow_point=False):
    global _active
    with _registry:
        if _active is not None:
            raise RuntimeError('Atlas capture already running')
        _active = Capture(slot, base, cid, follow_point=follow_point)
        return _active


def stop(session, reason='Stopped'):
    global _active
    with _registry:
        if _active is session:
            _active = None
        session.finish(reason)


class Capture:
    def __init__(self, slot, base, cid, clock=time.monotonic, follow_point=False):
        self.slot, self.base, self.cid = slot, base, cid
        self.initial_slot = slot
        self.follow_point = bool(follow_point)
        self.team = slot[:2]
        self.point_observations = {}
        self.point_status = 'Waiting for both team slots' if self.follow_point else 'Fixed slot'
        self.summaries = deque(maxlen=2048)
        self.summary_dropped = 0
        self.episode = None
        self.clock = clock
        self.origin = clock()
        self.lock = threading.Lock()
        self.running = True
        self.reason = 'Recording'
        self.deadlines = {}
        self.samples = deque(maxlen=1800)
        self.opponents = deque(maxlen=3600)
        self.events = deque(maxlen=1024)
        self.previous = None
        self.last = self.last_active = None
        self.peak_registrations = 0
        self.total = self.errors = self.disagreements = self.comparable = 0
        self.last_error = ''
        self.last_seen = None
        self.gaps = 0
        self.last_opponent = {}

    def claim(self, slot):
        if not self.running or (not self.follow_point and slot != self.slot and slot[:2] == self.team):
            return False
        now = self.clock()
        due = self.deadlines.get(slot, now)
        if now < due: return False
        self.deadlines[slot] = due+PERIOD if now-due<PERIOD else now+PERIOD
        return True

    def finish(self, reason):
        with self.lock:
            self._end_episode(reason)
            self.running = False
            self.reason = reason

    def _event(self, t, event, detail=''):
        self.events.append(dict(t=round(t,6), event=event, detail=detail))

    def _end_episode(self, reason):
        if self.episode is None: return
        self.episode['end_reason'] = reason
        if len(self.summaries) == self.summaries.maxlen: self.summary_dropped += 1
        self.summaries.append(self.episode)
        self.episode = None

    def _summarize(self, row, old):
        """Retain compact observed attack episodes, not inferred gameplay frames."""
        boundary = old is None or any(row[k]!=old[k] for k in ('slot','base','character_id','action_raw','damage_raw','property_a_raw','property_b_raw')) or row['action_clock']<old['action_clock']
        if old is not None:
            boundary |= row['phase']=='Pending countdown' and old['phase']!='Pending countdown'
            boundary |= row['registrations']<old['registrations']
        if boundary: self._end_episode('Boundary or observation gap')
        attack = row['packet_active'] or row['phase']=='Pending countdown'
        if self.episode is None and attack:
            self.episode = {k:row[k] for k in ('slot','base','character_id','action_raw','damage_raw','property_a_raw','property_b_raw','geometry_type')}
            self.episode.update(start_t=row['t'],last_t=row['t'],first_clock=row['action_clock'],last_clock=row['action_clock'],first_active_clock=None,last_active_clock=None,expired_clock=None,samples=0,active_samples=0,held_gate_samples=0,peak_registrations=0,phases=[])
        e=self.episode
        if e is None:return
        e['last_t']=row['t'];e['last_clock']=row['action_clock'];e['samples']+=1
        if row['phase'] not in e['phases']:e['phases'].append(row['phase'])
        e['peak_registrations']=max(e['peak_registrations'],row['registrations'])
        if row['gate_2118'] or row['gate_211c']:e['held_gate_samples']+=1
        if row['packet_active']:
            if e['first_active_clock'] is None:e['first_active_clock']=row['action_clock']
            e['last_active_clock']=row['action_clock'];e['active_samples']+=1
        if row['phase']=='Update skipped (-1 duration)':
            self._end_episode('Packet reset observed')
        elif row['phase']=='Expired marker':
            e['expired_clock']=row['action_clock']; self._end_episode('Expired marker observed')

    def _trim(self, t):
        for q in (self.samples, self.opponents, self.events):
            while q and q[0]['t'] < t-WINDOW:
                q.popleft()

    def reject(self, slot, message):
        with self.lock:
            if not self.running: return
            t = self.clock()-self.origin
            self.errors += 1
            if self.follow_point and slot[:2] == self.team: self.point_observations.pop(slot,None)
            if slot == self.slot:
                self._end_episode("Invalid sample")
                if self.previous is not None or self.last_error != message:
                    self._event(t, 'Sample gap', message)
                    self.gaps += 1
                self.previous = None
                self.last = None
                self.last_error = message
            else:
                self.last_opponent.pop(slot,None)
            self._trim(t)

    def observe(self, slot, base, blob, packet):
        """Called synchronously on the existing combat sampler thread."""
        if not self.running: return
        try:
            if not blob or len(blob) < 0x44A4:
                raise SnapshotError('Bulk read missing; no scalar substitution')
            if (base in BAD_PTRS or not valid_range(base,0x44A4) or u(blob,4) != SLOT_INDEX[slot]
                    or u(blob,0x14) not in CHAR_NAMES or not 0 < u(blob,0x24) <= 80000):
                raise SnapshotError('Slot identity invalid')
            if slot == self.slot or (self.follow_point and slot[:2] == self.team):
                snap = decode_fighter(slot,base,blob)
                if not self.follow_point and (base,snap.character_id) != (self.base,self.cid):
                    raise SnapshotError('Selected actor changed; restart capture')
            else:
                snap = None
        except (ValueError, KeyError, IndexError) as exc:
            self.reject(slot,str(exc)); return
        t = self.clock()-self.origin
        with self.lock:
            if not self.running: return
            if self.follow_point and snap is not None:
                self.point_observations[slot]=(t,bool(packet['point_active']))
                fresh=[(k,v[1]) for k,v in self.point_observations.items() if t-v[0]<.1]
                active_slots=[k for k,active in fresh if active]
                if len(fresh)!=2 or len(active_slots)!=1:
                    self.point_status='Point ambiguous or teammate sample unavailable'
                    if self.previous is not None:
                        self._end_episode('Point ambiguous'); self.gaps+=1
                        self._event(t,'Point unavailable',self.point_status)
                    self.previous=None; self.last=None
                    return
                chosen=active_slots[0]
                if slot!=chosen:return
                self.point_status='Following '+chosen
                if (slot,base,snap.character_id)!=(self.slot,self.base,self.cid):
                    self._end_episode('Point changed'); self.previous=None; self.last=None
                    self._event(t,'Point changed',f'{self.slot} → {slot}')
                    self.slot,self.base,self.cid=slot,base,snap.character_id
            if snap is None:
                row = dict(t=round(t,6),slot=slot,base=base,character_id=packet['char_id'],
                           hp=packet['current_hp'],action_id=packet['action_id'],
                           hitstun=packet['hitstun_remaining'],blockstun=packet['blockstun_remaining'],
                           reaction=packet['reaction_timer_remaining'],point_active=packet['point_active'])
                old = self.last_opponent.get(slot)
                if old and old['base']==base and old['character_id']==row['character_id'] and t-old['t']<0.1:
                    if old['hp']!=row['hp']:
                        self._event(t,'Opponent HP changed',f'{slot}: {old["hp"]} → {row["hp"]}')
                    if (old['hitstun'],old['blockstun'],old['reaction'])!=(row['hitstun'],row['blockstun'],row['reaction']) and (bool(old['hitstun']),bool(old['blockstun']),bool(old['reaction']))!=(bool(row['hitstun']),bool(row['blockstun']),bool(row['reaction'])):
                        self._event(t,'Opponent reaction changed',slot)
                self.last_opponent[slot]=row
                self.opponents.append(row); self._trim(t); return
            p=snap.collision
            active=bool(p.flags&1) and not bool(p.flags&2)
            # Legacy comparator is the existing sampler's first-three descriptor mask,
            # not the renderer's final frame-data-filtered visibility decision.
            legacy_mask=packet.get('hitbox_mask') if p.geometry_type==2 else None
            legacy=None if legacy_mask is None else bool(legacy_mask)
            mismatch=None if legacy is None else active!=legacy
            ledger=tuple((e.index,e.kind,e.key,e.count) for e in p.ledger if e.key!=-1)
            row=dict(t=round(t,6),slot=slot,base=base,character_id=snap.character_id,
                     action_raw=snap.action_raw,action_secondary_raw=snap.action_secondary_raw,
                     action_clock=snap.action_clock,delta=snap.delta,gate_2118=snap.gate_2118,gate_211c=snap.gate_211c,
                     phase=p.phase,flags=p.flags,delay=p.delay,duration=p.duration,damage_raw=p.authored_damage_raw,
                     property_a_raw=p.property_a_raw,property_b_raw=p.property_b_raw,geometry_type=p.geometry_type,
                     registrations=p.registrations,aggregate_limit=p.aggregate_limit,repeat_limit=p.repeat_limit,
                     repeat_interval=p.repeat_interval,ledger=ledger,packet_active=active,legacy_mask=legacy_mask,
                     disagreement=mismatch,hp=packet['current_hp'],point_active=bool(packet['point_active']))
            old=self.previous
            if old and t-old['t']>0.1:
                self._event(t,'Sample gap',f'{(t-old["t"])*1000:.0f} ms between samples'); self.gaps+=1; old=None
            if old is None:
                self._event(t,'Baseline',p.phase)
            else:
                if row['action_raw']!=old['action_raw'] or row['action_clock']<old['action_clock']:
                    self._event(t,'Action change / clock reset',f'0x{snap.action_raw:X} @ {snap.action_clock:g}')
                if row['phase']!=old['phase']: self._event(t,'Packet phase',p.phase)
                if (row['damage_raw'],row['property_a_raw'],row['property_b_raw'])!=(old['damage_raw'],old['property_a_raw'],old['property_b_raw']):
                    self._event(t,'Packet properties changed',f'raw damage {p.authored_damage_raw}')
                if row['registrations']!=old['registrations']:
                    self._event(t,'Registration counter changed',f'{old["registrations"]} → {p.registrations}')
                if row['ledger']!=old['ledger']: self._event(t,'Repeat ledger changed',f'{len(ledger)} occupied entries')
                if mismatch and not old['disagreement']: self._event(t,'Shadow disagreement','Packet flag vs first 3 descriptor mask')
            self._summarize(row,old)
            self.previous=row; self.last=snap; self.last_error=''; self.last_seen=t
            if active: self.last_active=snap
            self.peak_registrations=max(self.peak_registrations,p.registrations)
            self.total+=1
            if mismatch is not None: self.comparable+=1; self.disagreements+=int(mismatch)
            self.samples.append(row); self._trim(t)

    def view(self):
        with self.lock:
            if self.running: self._trim(self.clock()-self.origin)
            return dict(running=self.running,reason=self.reason,total=self.total,errors=self.errors,gaps=self.gaps,
                        comparable=self.comparable,disagreements=self.disagreements,peak=self.peak_registrations,
                        last=self.last,last_active=self.last_active,last_error=self.last_error,
                        age=None if self.last_seen is None else self.clock()-self.origin-self.last_seen,
                        recent=list(self.events)[-12:],timeline=list(self.samples)[-300:],
                        summary_count=len(self.summaries)+int(self.episode is not None),summary_dropped=self.summary_dropped,point_status=self.point_status,
                        hz=self._rate())

    def _rate(self):
        if len(self.samples)<2:return 0.0
        first=self.samples[max(0,len(self.samples)-120)]['t']; last=self.samples[-1]['t']
        return (min(120,len(self.samples))-1)/(last-first) if last>first else 0.0

    def export(self):
        with self.lock:
            if self.running: self._trim(self.clock()-self.origin)
            return dict(atlas_version=F.ATLAS_VERSION,expected_dol_sha1=F.DOL_SHA1,slot=self.slot,
                        base=self.base,character_id=self.cid,reason=self.reason,
                        initial_slot=self.initial_slot,follow_point=self.follow_point,point_status=self.point_status,
                        attack_summaries=list(self.summaries)+([dict(self.episode,phases=list(self.episode['phases']),end_reason='Still recording')] if self.episode is not None else []),summary_dropped=self.summary_dropped,
                        notes='Host monotonic time; cached sampler targets; periodic inspector identity/scene fence; non-atomic; registrations are not hits; comparator is first three legacy descriptors only; rolling 30 seconds for raw samples, up to 2048 completed attack episodes plus current; summaries are observation bounds, not exact frame data; follow point uses existing point_active heuristic; opponent observations are not attributed.',
                        total=self.total,errors=self.errors,gaps=self.gaps,comparable=self.comparable,
                        disagreements=self.disagreements,peak_registrations=self.peak_registrations,
                        samples=list(self.samples),opponents=list(self.opponents),events=list(self.events),
                        last_active=None if self.last_active is None else self.last_active.export())
