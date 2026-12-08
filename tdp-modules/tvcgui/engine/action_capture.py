"""Bounded opt-in observation lane on the existing combat sampler."""
from collections import deque
import threading
import time
from .action_queue import decode
from .fields import DOL_SHA1
from .action_evidence import Evidence, MAX_GAP
from .combat_evidence import CombatEvidence, decode_combat, correlate

_active=None
_registry=threading.Lock()
PERIOD=1/120
FENCE_TTL=.6
FENCE_PERIOD=.2

def current():return _active

def start(slot,base,cid,source=None,target=None,partner=None,opponents=(),fence_check=None):
    global _active
    with _registry:
        if _active is not None and _active.running:raise RuntimeError('Action capture already running')
        _active=ActionCapture(slot,base,cid,source,target,partner=partner,opponents=opponents,fence_check=fence_check)
        return _active

def stop(session,reason='Stopped'):
    global _active
    with _registry:
        if _active is session:_active=None
        session.finish(reason)

class ActionCapture:
    def __init__(self,slot,base,cid,source=None,target=None,clock=time.monotonic,partner=None,opponents=(),fence_check=None):
        self.slot,self.base,self.cid=slot,base,cid
        self.source,self.target=source,target
        self.clock=clock;self.origin=clock();self.fence_at=self.origin;self.next_due=self.origin
        self.fence_check=fence_check;self.next_fence=self.origin+FENCE_PERIOD
        self.lock=threading.Lock();self.running=True;self.reason='Recording'
        self.samples=deque(maxlen=3600);self.events=deque(maxlen=2048)
        self.total=self.errors=self.gaps=self.dropped_events=0
        self.previous=self.last=None;self.last_at=None;self.last_error=''
        self.previous_row=None;self.evidence=Evidence();self.combat=CombatEvidence()
        self.transition_details=deque(maxlen=2048);self.dropped_transition_details=0
        self.partner=None;self.opponents=[]
        if partner is not None:
            ps,pb,pc=partner
            if ps!=slot[:2]+('-C2' if slot.endswith('-C1') else '-C1'):raise ValueError('Partner must be the other team slot')
            if pb==base:raise ValueError('Aliased partner base')
            self.partner=ActionCapture(ps,pb,pc,clock=clock,fence_check=fence_check)
            self.partner.origin=self.origin
        used={base} | ({self.partner.base} if self.partner else set())
        for os,ob,oc in opponents:
            if os[:2]==slot[:2] or os not in ("P1-C1","P1-C2","P2-C1","P2-C2") or ob in used or any(o.slot==os for o in self.opponents):raise ValueError("Invalid opponent slot or aliased base")
            child=ActionCapture(os,ob,oc,clock=clock,fence_check=fence_check);child.origin=self.origin
            self.opponents.append(child);used.add(ob)
        self.counts={'action_changes':0,'clock_resets':0,'read_cursor_changes':0,'consumption_patterns':0,'target_after_source':0,'write_cursor_changes':0}
    def children(self):
        return ([self.partner] if self.partner else [])+self.opponents
    def lane(self,slot):
        return next((c for c in self.children() if c.slot==slot),None)
    def claim(self,slot):
        if not self.running:return False
        if slot!=self.slot:
            child=self.lane(slot);return child.claim(slot) if child else False
        now=self.clock()
        if now<self.next_due:return False
        self.next_due=max(now+1e-9,self.next_due+(int((now-self.next_due)/PERIOD)+1)*PERIOD)
        if self.fence_check is not None and now>=self.next_fence:
            try:
                self.fence_check(self.slot,self.base,self.cid)
                self.fence()
                self.next_fence=self.clock()+FENCE_PERIOD
            except Exception as exc:
                self.reject(slot,f"Fence failed: {exc}");self.finish(f"Fence failed: {exc}");return False
        return self.running
    def fence(self,slot=None):
        if slot is not None and slot!=self.slot:
            child=self.lane(slot)
            if child:child.fence(slot)
            return
        with self.lock:self.fence_at=self.clock()
    def finish(self,reason):
        with self.lock:self.running=False;self.reason=reason
        for child in self.children():
            if child.running:child.finish(reason)
    def event(self,t,kind,detail):
        if len(self.events)==self.events.maxlen:self.dropped_events+=1
        self.events.append(dict(t=round(t,6),event=kind,detail=detail))
    def reject(self,slot,reason):
        if slot!=self.slot:
            child=self.lane(slot)
            if child:child.reject(slot,reason)
            return
        with self.lock:
            if not self.running:return
            self.errors+=1
            if self.previous is not None or reason!=self.last_error:
                self.gaps+=1;self.event(self.clock()-self.origin,'Gap',reason)
            self.previous=self.last=None;self.previous_row=None;self.last_error=reason
    def observe(self,slot,base,blob):
        if not self.running:return
        if slot!=self.slot:
            child=self.lane(slot)
            if child:child.observe(slot,base,blob)
            return
        try:
            st=decode(slot,base,blob)
            if (base,st.character_id)!=(self.base,self.cid):raise ValueError('Selected actor changed')
        except (ValueError,IndexError,TypeError) as exc:self.reject(slot,str(exc));return
        now=self.clock();t=now-self.origin
        with self.lock:
            if not self.running:return
            if now-self.fence_at>FENCE_TTL:
                self.errors+=1
                if self.previous is not None or self.last_error!='Scene fence expired':
                    self.gaps+=1;self.event(t,'Gap','Scene fence expired')
                self.previous=self.last=None;self.previous_row=None;self.last_error='Scene fence expired';return
            p=self.previous
            row=dict(t=round(t,6),**st.export(),combat=decode_combat(blob,base))
            if p is not None and now-self.last_at>MAX_GAP:
                self.gaps+=1;self.event(t,'Gap','Host observation interval exceeded 80 ms');p=None
            if p is None:self.event(t,'Baseline',f'Action 0x{st.action:X}; cursors {st.read_cursor}/{st.write_cursor}')
            else:
                evidence=self.evidence.add(self.previous_row,row) if self.previous_row is not None else None
                if self.previous_row is not None:self.combat.add(self.previous_row,row)
                if evidence and (evidence['action_changed'] or evidence['read_changed'] or evidence['write_changed'] or any(evidence[a]!=evidence[b] for a,b in (('role_before','role_after'),('point_before','point_after'),('request_before','request_after'),('restriction_before','restriction_after')))):
                    if len(self.transition_details)==self.transition_details.maxlen:self.dropped_transition_details+=1
                    self.transition_details.append(evidence)
                if evidence and evidence['collapsed_queue']:
                    candidate=evidence['retained_action_candidate']
                    self.event(t,'Collapsed queue observation',f'Read/write both advanced; retained candidate 0x{candidate:X}; '+('matches new action' if evidence['candidate_matches_target'] else 'no target match')+'; intermediate state unobserved')
                if evidence and evidence['freeze_transition']:
                    self.event(t,'Action changed during freeze',f'0x{p.action:X} → 0x{st.action:X}; freeze {p.freeze} → {st.freeze}')
                if p.write_cursor!=st.write_cursor:
                    self.counts['write_cursor_changes']+=1;self.event(t,'Write cursor changed',f'{p.write_cursor} → {st.write_cursor}; not proof of input')
                if p.read_cursor!=st.read_cursor:
                    self.counts['read_cursor_changes']+=1
                    # Stronger pattern, not proof: other paths clear these fields too.
                    pattern=p.nonempty and st.secondary==0xffffffff and st.field_4468==0 and st.countdown==0
                    if pattern:self.counts['consumption_patterns']+=1
                    self.event(t,'Consumption-like pattern' if pattern else 'Read cursor changed',f'{p.read_cursor} → {st.read_cursor}; prior head {p.head.action_candidate if p.head else "unknown"}; not commitment')
                if p.action!=st.action:
                    self.counts['action_changes']+=1
                    self.event(t,'Action changed',f'0x{p.action:X} → 0x{st.action:X}')
                    if self.source is not None and self.target is not None and p.action==self.source and st.action==self.target:
                        self.counts['target_after_source']+=1;self.event(t,'Selected route observed','Adjacent source → target observation; cause unproven')
                elif st.clock+1e-4<p.clock:
                    self.counts['clock_resets']+=1;self.event(t,'Same-ID clock reset',f'{p.clock:g} → {st.clock:g}; restart or discontinuity')
                for name,label in [('countdown','Countdown +44D8'),('qualification_countdown','Qualification countdown +44C8'),('role','Combat role'),('partner_request','Partner request'),('point_raw','Point marker'),('partner_restriction','Partner restriction'),('freeze','Freeze gate'),('secondary','Secondary action'),('input_held','Held input word'),('input_pressed','Pressed input word'),('command_candidate_raw','Raw command candidate'),('accepted_candidate_raw','Accepted candidate field')]:
                    a,b=getattr(p,name),getattr(st,name)
                    # Don't flood log with every tick of a countdown.
                    if a!=b and (name not in ('countdown','qualification_countdown','freeze') or a<=0 or b<=0 or b>a):self.event(t,label,f'{a} → {b}')
                if p.qualification()!=st.qualification():self.event(t,'Known qualification changed',str(st.qualification()))
            self.samples.append(row);self.total+=1;self.previous_row=row
            self.previous=self.last=st;self.last_at=now;self.last_error=''
    def view(self):
        with self.lock:
            return dict(last=self.last,age=None if self.last_at is None else self.clock()-self.last_at,total=self.total,errors=self.errors,gaps=self.gaps,counts=dict(self.counts),recent=list(self.events)[-80:],running=self.running,reason=self.reason,last_error=self.last_error,combat_last=self.previous_row.get('combat') if self.previous_row else None,evidence=self.evidence.export(recent_limit=80))
    def combat_view(self):
        with self.lock:return self.combat.export()
    def export(self):
        with self.lock:
            result=dict(schema='atlas-action-capture-v2',atlas_version='7.35',expected_dol_sha1=DOL_SHA1,slot=self.slot,base=self.base,character_id=self.cid,source=self.source,target=self.target,total=self.total,errors=self.errors,gaps=self.gaps,dropped_samples=self.total-len(self.samples),dropped_events=self.dropped_events,counts=dict(self.counts),reason=self.reason,notes='Host time; non-atomic; periodic identity fence; partial qualification excludes global latch and prior local state; cursor movement is not commitment; adjacent actions do not establish cancel causality.',samples=list(self.samples),events=list(self.events),evidence=self.evidence.export(),transition_details=list(self.transition_details),dropped_transition_details=self.dropped_transition_details)
            result['combat_evidence']=self.combat.export()
        result['partner']=self.partner.export() if self.partner else None
        result['opponents']=[child.export() for child in self.opponents]
        result['pair_notes']='Independent per-slot observations on a shared host-time origin; not atomic; no partner causality inferred.'
        lanes=[result]+([result['partner']] if result['partner'] else [])+result['opponents']
        result['combat_correlation']=correlate({x['slot']:x['combat_evidence'] for x in lanes})
        return result
