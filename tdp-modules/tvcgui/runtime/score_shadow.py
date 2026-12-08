"""Independent conservative match audit; never awards, removes, or writes points.
Consumes the existing director observations and production engine events only.
"""
from collections import deque
from .state_engine import native_result, DELTAS, RESULT_PHASES

MAX_GAP=.5


class ScoreShadow:
    def __init__(self):
        self.history=deque(maxlen=256);self.prev=None;self.epoch=0;self.reset()
    def reset(self):
        self.owner=None;self.baseline=None;self.armed=False;self.pending=None
        self.confirmed=False;self.corroborated=False;self.invalid=False;self.reason='Waiting for observed initialization'
    def emit(self,o,kind,detail):
        self.history.append(dict(t=o.t,epoch=self.epoch,kind=kind,detail=detail))
    def fail(self,o,reason):
        if not self.invalid:self.emit(o,'REVIEW_REQUIRED',reason)
        self.invalid=True;self.reason=reason
    @staticmethod
    def counters(o):
        c=o.counters
        return tuple(c) if c is not None and len(c)==6 and all(isinstance(x,int) and 0<=x<=0xffffffff for x in c) else None
    def step(self,o,events=()):
        p=self.prev;c=self.counters(o)
        if o.status!='sampled':
            if self.armed or self.pending:self.fail(o,'Unreadable director observation during match')
            if o.status in ('disconnected','game_id_unverified'):
                self.reset();self.prev=None
            return
        if p and (o.t<=p.t or o.t-p.t>MAX_GAP) and self.armed:self.fail(o,'Host observation discontinuity')
        same=bool(self.owner and o.director==self.owner)
        new_init=bool(o.director and o.phase==0 and (not p or p.director!=o.director or p.phase not in (-1,0)))
        exiting=bool(self.owner and (not same or new_init))
        if exiting:
            if self.pending and self.confirmed and not self.invalid and not self.corroborated and p and p.phase in (12,11):self.check(o,c)
            if self.pending and not self.corroborated:self.emit(o,'EXIT_WITHOUT_CORROBORATION',self.pending)
            self.reset()
        if new_init or (o.director and o.phase==0 and self.owner is None):
            self.reset();self.epoch+=1;self.owner=o.director;self.reason='Initialization observed';self.emit(o,'INIT',str(o.director))
        if self.owner and o.director==self.owner:
            if o.phase==4:
                if self.pending or self.confirmed:self.fail(o,'Returned to combat after result')
                if not self.armed and p and p.director==o.director and p.phase in (0,1,2,3):
                    if o.mode==2 and (o.timer_initial or 0)>0 and c is not None:
                        self.armed=True;self.baseline=c;self.reason='Timed versus candidate armed';self.emit(o,'ARMED',str(c))
                    else:self.reason='Not verified timed versus / baseline unavailable'
                if self.armed and c is not None and c!=self.baseline:self.fail(o,'Counter changed during combat')
            elif self.armed and o.phase in RESULT_PHASES:
                r=native_result(o)
                if r is not None and self.pending is not None and r!=self.pending:self.fail(o,'Conflicting native result')
                if o.phase==9 and r and self.pending is None and not self.invalid:
                    self.pending=r;self.reason='Native result candidate';self.emit(o,'PENDING',r)
                if o.phase in (12,11) and self.pending and r==self.pending and not self.invalid:
                    if not self.confirmed:self.confirmed=True;self.emit(o,'RESULT_PHASES_MATCH',r);self.reason='Awaiting counter corroboration'
                if self.confirmed and r==self.pending:self.check(o,c)
                elif self.confirmed and r is None:self.fail(o,'Result evidence unavailable after confirmation')
        for e in events:
            if e.kind=='RESULT_OBSERVED':self.emit(o,'PRODUCTION_RESULT_OBSERVED',f'{e.detail}; shadow={self.reason}')
            elif e.kind in ('RESULT_REWOUND','RESULT_CONFLICT','RESULT_COUNTER_REVERSED_OR_CHANGED'):self.emit(o,'PRODUCTION_REVIEW_EVENT',e.kind)
        self.prev=o
    def check(self,o,c):
        if self.invalid or c is None or self.baseline is None:return
        delta=tuple(b-a for a,b in zip(self.baseline,c))
        if delta==DELTAS[self.pending]:
            if not self.corroborated:self.corroborated=True;self.reason='Counter corroborated (not rollback-final)';self.emit(o,'CORROBORATED',self.pending)
        elif self.corroborated or any(delta):self.fail(o,'Unexpected or reversed native counter delta')
    def export(self):
        return dict(epoch=self.epoch,armed=self.armed,pending=self.pending,confirmed=self.confirmed,corroborated=self.corroborated,review_required=self.invalid,reason=self.reason,events=list(self.history),policy='Shadow only; no score authority or rollback confirmation')
