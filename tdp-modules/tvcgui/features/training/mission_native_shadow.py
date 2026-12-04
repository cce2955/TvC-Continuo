"""Read-only ATK6 Mission shadow: never installs hooks or advances live missions."""
from __future__ import annotations
import struct
import time

BASE=0x817F1000
HEADER=0x20
COUNT=32
SIZE=0x60
SPAN=HEADER+COUNT*SIZE
CALLER=0x8004E8A8
ROSTER=0x803C9FCC
ROSTER_SIZE=0x1c
SLOTS=(('P1-C1',0),('P1-C2',16),('P2-C1',8),('P2-C2',24))

def u32(blob,offset=0):
    return struct.unpack_from('>I',blob,offset)[0]

def valid(blob):
    return len(blob)==SPAN and struct.unpack_from('>4I',blob,4)==(0x41544B36,6,COUNT,SIZE)

def record(blob,seq):
    off=HEADER+(seq&(COUNT-1))*SIZE
    words=struct.unpack_from('>24I',blob,off)
    if words[0]!=seq or words[18]!=seq:
        return None
    keys=('sequence','attacker','defender','property_b','property_a','result_a','result_b','route_arg','packet','caller','authored_damage','phase_a','phase_b','runtime_status','packet_owner','action_id','calculated_damage','calc_aux','calc_sequence','applied_damage','application_sequence')
    row=dict(zip(keys,words))
    row['applied_damage']=struct.unpack('>i',struct.pack('>I',row['applied_damage']))[0]
    return row

class Cursor:
    def __init__(self):
        self.floor=None
        self.last=None
        self.anchor=None
    def clear(self):
        self.floor=self.last=self.anchor=None
    def poll(self,blob):
        """Return (status, rows, lost). Incomplete newest collision is retried."""
        if not valid(blob):
            self.clear(); return 'invalid_header',[],0
        high=u32(blob)
        if self.last is None:
            self.floor=self.last=high
            self.anchor=record(blob,high) if high else None
            return 'baseline',[],0
        if high<self.last:
            self.clear(); self.last=self.floor=high
            self.anchor=record(blob,high) if high else None
            return 'rewind_or_wrap',[],0
        # A completed retained record changing at the same sequence is evidence
        # of a discontinuity. Ignore application fields of an incomplete anchor.
        if self.anchor and high-self.last<COUNT:
            current=record(blob,self.last)
            if not current or any(current[k]!=self.anchor[k] for k in ('attacker','defender','packet','action_id','caller','calculated_damage')):
                self.clear(); self.floor=self.last=high
                self.anchor=record(blob,high) if high else None
                return 'retained_record_changed',[],0
        delta=high-self.last
        if delta>COUNT:
            lost=delta-COUNT
            self.last=high; self.anchor=record(blob,high)
            return 'overflow_rebaseline',[],lost
        rows=[]
        for seq in range(self.last+1,high+1):
            r=record(blob,seq)
            if r is None:
                # Pending next allocation can overwrite the oldest ring slot.
                # Do not silently bridge a missing record.
                self.last=high; self.anchor=record(blob,high)
                return 'record_gap_rebaseline',[],1
            collision=r['caller']==CALLER
            applied=r['application_sequence']==seq
            if collision and not applied and seq==high:
                return 'awaiting_application',rows,0
            r['status']=('non_collision' if not collision else 'application_missing' if not applied else 'positive_damage' if r['applied_damage']>0 else 'nonpositive_damage')
            rows.append(r); self.last=seq; self.anchor=r
        return 'ok',rows,0

class ReadOnlyMailbox:
    def __init__(self,read,hook_specs):
        self.read=read; self.hooks=tuple(hook_specs)
    def snapshot(self):
        # Exact hook and cave bytes, not merely a magic value. No install call.
        if self.read(0x80000000,6)!=b'STKE08':
            return 'wrong_game',None,None
        for addr,word,cave,code in self.hooks:
            if self.read(addr,4)!=struct.pack('>I',word) or self.read(cave,len(code))!=code:
                return 'hooks_not_owned',None,None
        roster=self.read(ROSTER,ROSTER_SIZE)
        a=self.read(BASE,SPAN); b=self.read(BASE,SPAN)
        if a!=b or len(roster)!=ROSTER_SIZE or self.read(ROSTER,ROSTER_SIZE)!=roster:
            return 'unstable_snapshot',None,None
        if not valid(a):return 'invalid_header',None,None
        if self.read(0x80000000,6)!=b'STKE08':return 'wrong_game',None,None
        return 'ok',a,{slot:u32(roster,offset) for slot,offset in SLOTS}

def compare(row,roster,owner,steps,resolve,match,legacy_index):
    """Candidate labels, not a verdict: ATK6 doesn't capture guard/origin."""
    attacker=[s for s,p in roster.items() if p and p==row['attacker']]
    defender=[s for s,p in roster.items() if p and p==row['defender']]
    result=dict(row)
    result.update(attacker_slots='|'.join(attacker),defender_slots='|'.join(defender),legacy_step=legacy_index,labels='',matching_steps='',expected_match=False,classification=row['status'])
    if row['status']!='positive_damage':return result
    if owner not in attacker or not defender or any(s[:2]==owner[:2] for s in defender):
        result['classification']='other_or_unmapped_fighter';return result
    if len(attacker)!=1 or len(defender)!=1:
        result['classification']='ambiguous_roster';return result
    labels=list(resolve(row['action_id'] & 0x7fff))
    indices=[s.index for s in steps if any(match(label,list(s.labels)+([s.input_notation] if s.input_notation else [])) for label in labels)]
    result.update(expected_labels=' | '.join(steps[legacy_index].labels) if 0<=legacy_index<len(steps) else '',labels=' | '.join(labels),matching_steps=','.join(map(str,indices)),expected_match=legacy_index in indices,classification='contact_label_candidate' if labels else 'unmapped_contact_action')
    # A pointer matching the attacker does not prove a melee attack.
    result['origin_unverified']=True;result['guard_unverified']=True
    return result

def run(manager):
    """Diagnostic-only worker; uses the existing explicit session recorder."""
    from tvcgui.platform.dolphin import rbytes
    from tvcgui.features.training import attack_property_profiler as a
    from tvcgui.features.training.mission_runtime_v2 import compile_steps
    from tvcgui.runtime.session_recording import recorder
    specs=((a.RESOLVER_HOOK_ADDR,a.resolver_hook_word(),a.RESOLVER_CAVE_ADDR,a.resolver_stub_bytes()),(a.RESOLVER_EXIT_HOOK_ADDR,a.resolver_exit_hook_word(),a.RESOLVER_EXIT_CAVE_ADDR,a.resolver_exit_stub_bytes()),(a.RESOLVER_COLLISION_RETURN_HOOK_ADDR,a.resolver_collision_return_hook_word(),a.RESOLVER_COLLISION_RETURN_CAVE_ADDR,a.resolver_collision_return_stub_bytes()),(a.RESOLVER_APPLY_HOOK_ADDR,a.resolver_apply_hook_word(),a.RESOLVER_APPLY_CAVE_ADDR,a.resolver_apply_stub_bytes()))
    reader=ReadOnlyMailbox(rbytes,specs); cursor=Cursor(); boundary=None; roster_prev=None; status_prev=None
    stop=manager._mission_realtime_stop
    while not stop.is_set():
        try:
            with manager._mission_realtime_lock:
                ctx=dict(manager._mission_realtime_context)
                generation=manager._mission_realtime_context_generation
                legacy=(manager._mission_realtime_result
                        if manager._mission_realtime_result_key==tuple(ctx.get('key') or ()) else None)
                active=manager._active_slot and not manager.selector_open
            if not active or not ctx.get('key') or not recorder.status()[0]:
                cursor.clear(); boundary=roster_prev=status_prev=None; stop.wait(.05);continue
            key=(generation,tuple(ctx['key']))
            if key!=boundary:
                cursor.clear(); roster_prev=status_prev=None; boundary=key
            status,blob,roster=reader.snapshot()
            if status=='ok':
                if roster_prev is not None and roster_prev!=roster:
                    cursor.clear(); status_prev=None
                roster_prev=roster
                status,rows,lost=cursor.poll(blob)
            else:
                rows=[];lost=0
                if status!='unstable_snapshot':cursor.clear();roster_prev=None
            with manager._mission_realtime_lock:
                if manager._mission_realtime_context_generation!=generation or not manager._active_slot or manager.selector_open:
                    cursor.clear(); boundary=None;continue
            common={'mission':str(ctx.get('mission_id','')),'route_slot':str(ctx.get('route_slot','')),'generation':generation,'char_id_hint':int(ctx.get('char_id',0) or 0),'legacy_attempt':int(legacy.attempt_id) if legacy else 0,'legacy_cursor':int(legacy.event_cursor) if legacy else 0}
            if status!=status_prev or lost:
                recorder.capture_event(time.monotonic(),'mission_native_shadow_status',{**common,'status':status,'lost':lost,'cursor':cursor.last})
                status_prev=status
            if rows:
                steps=compile_steps(ctx.get('steps',[]))
                for row in rows:
                    owner=common['route_slot']
                    result=compare(row,roster,owner,steps,lambda aid:manager._action_label_candidates(aid,int(ctx.get('char_id',0))),manager._mission_label_matches,int(legacy.progress_index) if legacy else -1)
                    recorder.capture_event(time.monotonic(),'mission_native_shadow_contact',{**common,**result})
        except Exception as exc:
            cursor.clear(); boundary=None
            if status_prev!='error':
                recorder.capture_event(time.monotonic(),'mission_native_shadow_status',{'status':'error','error':str(exc)[:300]})
            status_prev='error';stop.wait(.2);continue
        stop.wait(.02)
