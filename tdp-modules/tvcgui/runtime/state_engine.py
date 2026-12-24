"""TvC STKE08 shared runtime state, read-only shadow engine (V1).
No guest writes, no production consumers, no rollback confirmation claims.
One owner should call step() serially and distribute immutable updates.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from collections import deque
import struct

DIRECTOR=0x803EFB4C
MENU=0x809BCE28
COUNTERS=0x803EB9FC
CONFIG=0x803EB7DC
SELECT=0x809BCECC
RESULT_PHASES=(9,12,11)
MASK_END=0x100
# Physical order: wins P1/P2, losses P1/P2, no-winner pair.
DELTAS={'P1':(1,0,0,1,0,0),'P2':(0,1,1,0,0,0),
        'DOUBLE_KO':(0,0,0,0,1,1),'TIED_TIMEOUT':(0,0,0,0,1,1)}

def signed(x):
    return x-2**32 if x is not None and x>=2**31 else x

def word(b,o=0):
    return struct.unpack_from('>I',b,o)[0] if b is not None and len(b)>=o+4 else None

def valid(p,n=4):
    return isinstance(p,int) and p%4==0 and (0x80000000<=p<=0x81800000-n or 0x90000000<=p<=0x94000000-n)

@dataclass(frozen=True)
class Observation:
    t: float
    status: str='sampled'
    director: int|None=None
    phase: int|None=None
    timer_initial: int|None=None
    timer_remaining: int|None=None
    mode: int|None=None
    menu: int|None=None
    menu_type: int|None=None
    menu_self: int|None=None
    menu_action: int|None=None
    menu_local: int|None=None
    select: int|None=None
    stage: int|None=None
    result_bits: int|None=None
    result_bytes: int|None=None
    p1_result: int|None=None
    p2_result: int|None=None
    counters: tuple[int,...]|None=None

    @classmethod
    def from_atlas(cls,s):
        # R1 raw fields are sparse. Never carry stale raw values across polls.
        r=s.get('director_result_words') or {}
        raw=bytes.fromhex(s['director_raw']) if s.get('director_raw') else None
        def field(o):return r.get(f'{o:02x}',word(raw,o))
        g=s.get('globals') or {}
        return cls(float(s.get('t',0)),s.get('status','unknown'),s.get('director'),signed(s.get('phase')),
            s.get('director_38_signed'),s.get('director_3c_signed'),g.get('config_04'),s.get('menu'),s.get('menu_type'),s.get('menu_self'),s.get('menu_6c'),s.get('menu_70'),signed(g.get('select_state')),g.get('stage_cursor'),field(0),field(0x20),field(0x10),field(0x14),tuple(s['native_counters']) if s.get('native_counters') is not None else None)

class Reader:
    """Small fenced reads, not an atomic Dolphin frame snapshot."""
    def __init__(self,io):self.io=io
    def sample(self,t,mem2=True):
        def read(a,n):
            if not valid(a,n) or (a>=0x90000000 and not mem2):return None
            try:
                b=self.io.rbytes(a,n)
                return bytes(b) if b is not None and len(b)==n else None
            except Exception:return None
        def u(a):return word(read(a,4))
        if read(0x80000000,6)!=b'STKE08':return Observation(t,'game_id_unverified')
        d,m=u(DIRECTOR),u(MENU)
        db=read(d,0x40) if valid(d,0x40) else None
        mb=read(m,0x74) if valid(m,0x74) else None
        a=read(COUNTERS,24); config=u(CONFIG); select=u(SELECT); stage=u(0x809BCEE0)
        # Fence battle ownership separately from frontend ownership. During combat,
        # transient menu pointers must not invalidate a coherent battle director.
        status='sampled'
        if d is None or (d and db is None):status='partial_sample'
        elif u(DIRECTOR)!=d or (db and read(d,0x24)!=db[:0x24]):status='torn_sample'
        menu_ok=(m is not None and (not m or mb is not None) and u(MENU)==m
                 and (not mb or read(m+0x6c,8)==mb[0x6c:0x74]) and u(SELECT)==select)
        if not menu_ok:
            if not d and status=='sampled':status='torn_sample' if m is not None and mb is not None else 'partial_sample'
            m=mb=select=stage=None
        counters=struct.unpack('>6I',a) if a is not None and read(COUNTERS,24)==a else None
        return Observation(t,status,d,signed(word(db,12)),signed(word(db,0x38)),signed(word(db,0x3c)),config,m,word(mb,4),word(mb,0x4c),word(mb,0x6c),word(mb,0x70),signed(select),stage,word(db),word(db,0x20),word(db,0x10),word(db,0x14),counters)

@dataclass(frozen=True)
class State:
    scene: str
    action: str
    lifecycle: str
    audio_context: str
    mode: str
    phase: int|None
    generation: int
    result: str|None
    counter_evidence: str
    ko_window_candidate: bool
    quality: str

@dataclass(frozen=True)
class Event:
    t: float
    kind: str
    generation: int
    detail: str

@dataclass(frozen=True)
class Update:
    state: State
    events: tuple[Event,...]

def native_result(o):
    if o.phase not in RESULT_PHASES or o.result_bits is None or not o.result_bits&MASK_END:return None
    mask=o.result_bits&7
    if mask==1:return 'TIED_TIMEOUT'
    if mask==2:return 'DOUBLE_KO'
    if mask==4 and o.result_bytes is not None:
        p1=(o.result_bytes>>24)&255;p2=(o.result_bytes>>16)&255
        # Native result bytes and counters corroborate, rather than health guesses.
        if (p1,p2)==(1,0) and o.p1_result is not None and o.p1_result>0 and o.p2_result==0:return 'P1'
        if (p1,p2)==(0,1) and o.p2_result is not None and o.p2_result>0 and o.p1_result==0:return 'P2'
    return None

def classify(o):
    if o.status!='sampled':return 'UNKNOWN','UNREADABLE','UNKNOWN','HOLD','unknown'
    if o.director:
        mode='training' if o.mode==11 and o.timer_initial==-120 else ('versus_candidate' if o.mode==2 and (o.timer_initial or 0)>0 else ('timed_mode_'+str(o.mode) if (o.timer_initial or 0)>0 else 'unknown'))
        if o.phase==-1:return 'BATTLE','LOADING','ENTERING','BATTLE',mode
        if o.phase in (0,1,2,3):return 'BATTLE',f'INTRO_{o.phase}','ENTERING','BATTLE',mode
        if o.phase==4:
            action='PAUSE_CANDIDATE' if o.menu_type==0xFFFE0001 else 'COMBAT'
            return 'BATTLE',action,'ACTIVE','BATTLE',mode
        if o.phase in RESULT_PHASES:return 'BATTLE',f'RESULT_{o.phase}','EXITING','BATTLE',mode
        return 'BATTLE',f'UNMAPPED_PHASE_{o.phase}','UNKNOWN','HOLD',mode
    if o.menu and o.menu_self==o.menu:
        if o.select==12:return 'RESULTS','RESULTS_MENU','ACTIVE','RESULTS','unknown'
        if o.menu_type==8 and o.select==-1:
            return 'FRONTEND',('OPTIONS_CANDIDATE' if (o.menu_action,o.menu_local)==(5,1) else 'MAIN_MENU' if o.menu_local==0 else f'LOCAL_{o.menu_local}'),'ACTIVE','FRONTEND','unknown'
        if o.menu_type==15:
            if o.select==0 and o.menu_local==0 and o.stage is not None and o.menu_action==o.stage:return 'STAGE_SELECT','BROWSE','ACTIVE','STAGE_SELECT','unknown'
            if o.select==0 and o.menu_local==1:return 'STAGE_SELECT','CONFIRM_TRANSITION','EXITING','STAGE_SELECT','unknown'
            if o.select==1 and o.menu_local in (0,1,2):return 'CHARACTER_SELECT',('CONFIRM_CANDIDATE' if o.menu_local==2 else 'SELECT'),'ACTIVE','CHARACTER_SELECT','unknown'
    return 'UNKNOWN','TRANSITION_OR_UNMAPPED','UNKNOWN','HOLD','unknown'

class Engine:
    """Shadow proposals only. A counter-backed observation is NOT rollback-final."""
    def __init__(self,history_size=512):
        self.history=deque(maxlen=history_size);self.subscribers=[];self.generation=0
        self.prev=None;self.last_state=None;self.armed=False;self.seen_zero=False
        self.baseline=None;self.pending=None;self.observed=False;self.verified=False
        self.result_phase_seen=False;self.counter_invalid=False;self.result_conflict=False
    def subscribe(self,fn):self.subscribers.append(fn);return lambda:self.subscribers.remove(fn)
    def step(self,o):
        events=[]
        def emit(kind,detail=''):
            e=Event(o.t,kind,self.generation,detail);events.append(e);self.history.append(e)
        def clear(reason):
            if self.pending and not self.verified:
                emit('RESULT_UNCORROBORATED_AT_EXIT' if self.observed else 'RESULT_CANCELLED',f'{self.pending}: {reason}')
            self.armed=False;self.seen_zero=False;self.baseline=None;self.pending=None
            self.observed=False;self.verified=False;self.result_phase_seen=False;self.counter_invalid=False;self.result_conflict=False
        scene,action,life,audio,mode=classify(o)
        if o.status!='sampled':
            # Disconnection or unreadable data cannot generate a result or a new lifecycle.
            # After disconnect, require a fresh observed initialization.
            if o.status in ('disconnected','game_id_unverified'):
                clear(o.status);self.prev=None
        else:
            p=self.prev
            new_owner=p is None or p.director!=o.director
            if (p and p.phase in (12,11) and (new_owner or o.phase in (-1,0))
                    and self.pending and self.observed and not self.verified
                    and not self.counter_invalid and not self.result_conflict
                    and self.baseline is not None and o.counters is not None
                    and tuple(b-a for a,b in zip(self.baseline,o.counters))==DELTAS[self.pending]):
                self.verified=True;emit('RESULT_COUNTER_CORROBORATED',self.pending)
            if new_owner or not o.director:
                if new_owner:clear('director ownership changed')
            if o.director and o.phase in (-1,0) and (new_owner or (p and p.phase not in (-1,0))):
                # A new init after active/result is a candidate reset, not rollback proof.
                clear('initialization observed');self.generation+=1;emit('LIFECYCLE_INIT',str(o.director))
            if o.director and o.phase==0:self.seen_zero=True
            if o.director and o.phase==4:
                if p and p.phase in RESULT_PHASES:
                    if self.pending:emit('RESULT_REWOUND',self.pending)
                    # Never issue a second event for the same lifecycle.
                    self.pending=None;self.result_phase_seen=False
                    if self.observed or self.verified:self.result_conflict=True
                if self.seen_zero and not self.armed and p and p.phase in (0,1,2,3) and (o.timer_initial or 0)>0:
                    self.armed=True;self.baseline=o.counters;emit('MATCH_ARMED',mode)
                if self.armed and self.baseline is None and o.counters is not None and not self.observed and not self.result_phase_seen:
                    self.baseline=o.counters;emit('COUNTER_BASELINE_RECOVERED',str(o.counters))
                if self.armed and self.baseline is not None and o.counters is not None and o.counters!=self.baseline:
                    if not self.counter_invalid:emit('COUNTER_CHANGED_IN_COMBAT',str(o.counters))
                    self.counter_invalid=True
            if self.armed and o.phase in RESULT_PHASES:
                r=native_result(o)
                if o.phase==9 and r:
                    if self.pending is None and not self.result_conflict:self.pending=r;emit('RESULT_PENDING',r)
                    elif self.pending!=r and not self.result_conflict:
                        self.result_conflict=True;emit('RESULT_CONFLICT',str(r))
                    self.result_phase_seen=True
                # Recover a missed phase 9 only with a decisive native result,
                # expired timer and exact independent native counter evidence.
                if (o.phase in (12,11) and r in ('P1','P2') and o.timer_remaining == 0
                    and self.pending is None and not self.observed and not self.result_conflict
                    and not self.counter_invalid and self.baseline is not None and o.counters is not None
                    and tuple(b-a for a,b in zip(self.baseline,o.counters)) == DELTAS[r]):
                    self.pending=r; self.result_phase_seen=True; emit('RESULT_PENDING',r)
                if o.phase in (12,11) and self.pending and r==self.pending and self.result_phase_seen and not self.result_conflict:
                    if not self.observed:self.observed=True;emit('RESULT_OBSERVED',r)
                if self.pending and self.verified and self.baseline is not None and o.counters is not None and tuple(b-a for a,b in zip(self.baseline,o.counters))!=DELTAS[self.pending] and not self.result_conflict:
                    self.result_conflict=True;emit('RESULT_COUNTER_REVERSED_OR_CHANGED',self.pending)
                if self.pending and self.observed and not self.verified and not self.result_conflict and not self.counter_invalid and self.baseline is not None and o.counters is not None:
                    delta=tuple(b-a for a,b in zip(self.baseline,o.counters))
                    if delta==DELTAS[self.pending]:self.verified=True;emit('RESULT_COUNTER_CORROBORATED',self.pending)
            self.prev=o
        evidence=('unavailable' if o.status!='sampled' else 'invalid' if self.counter_invalid or self.result_conflict else 'corroborated' if self.verified else 'unavailable' if self.baseline is None or o.counters is None else 'pending')
        # Candidate only: not safe to enable patches based solely on these phases.
        state=State(scene,action,life,audio,mode,o.phase,self.generation,self.pending,evidence,
                    o.status=='sampled' and o.phase in (9,12) and native_result(o) in ('P1','P2','DOUBLE_KO') and (o.timer_remaining or 0)>0,o.status)
        if self.last_state is None or (scene,action,life)!=(self.last_state.scene,self.last_state.action,self.last_state.lifecycle):emit('STATE_CHANGED',f'{scene}.{action}.{life}')
        self.last_state=state
        update=Update(state,tuple(events))
        for fn in tuple(self.subscribers):
            try:fn(update)
            except Exception as e:self.history.append(Event(o.t,'SUBSCRIBER_ERROR',self.generation,repr(e)))
        return update
