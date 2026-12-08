"""Read-only A6.5 combat evidence. Registration is not a damage receipt.
All times are host observation intervals, not game frames. No guest reads.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, deque
from . import fields as F
from .snapshot import u
from .action_evidence import MAX_GAP
from .contact_episodes import consolidate
from tvcgui.core.constants import (RUNTIME_BLOCKSTUN_REMAINING_OFF, RUNTIME_HITSTUN_REMAINING_OFF,
                                    RUNTIME_REACTION_TIMER_OFF, RUNTIME_IMPACT_FREEZE_OFF)

EDGE_LIMIT = 2048
MATCH_SKEW = 1/60
MATCH_MAX_INTERVAL = .04
TIMERS = ('blockstun','hitstun','untech','reaction','pending_freeze')


def decode_combat(blob, base):
    """Called only after the action decoder validates the bulk actor identity."""
    max_hp, hp, aux = (u(blob,o) for o in (0x24,0x28,0x2c))
    max_valid = 0 < max_hp <= 80000
    p=F.PACKET
    valid = (u(blob,p+0x2a0)==base+F.DELTA and u(blob,p+0x2a4) in (1,2)
             and u(blob,p+0x2a8)==base+F.SHAPES and u(blob,p+0x2ac)==base+F.COMPANION
             and u(blob,p+0x2b0)==F.CAPACITY)
    return dict(hp=hp if max_valid and hp<=max_hp else None, aux_hp=aux if max_valid and aux<=max_hp else None,
                max_hp=max_hp if max_valid else None,
                blockstun=u(blob,RUNTIME_BLOCKSTUN_REMAINING_OFF),hitstun=u(blob,RUNTIME_HITSTUN_REMAINING_OFF),
                untech=u(blob,0x1220),reaction=u(blob,RUNTIME_REACTION_TIMER_OFF),
                pending_freeze=u(blob,RUNTIME_IMPACT_FREEZE_OFF),fighter_combo=u(blob,0x11c4),
                packet_valid=valid,registrations=u(blob,p+0x7c) if valid else None,
                damage_raw=u(blob,p+0x28) if valid else None,packet_flags=u(blob,p) if valid else None,
                property_b_raw=u(blob,p+0x20) if valid else None)


def edges(p,c):
    a,b=p.get('combat'),c.get('combat')
    if not a or not b or not 0<c['t']-p['t']<=MAX_GAP or any(p[k]!=c[k] for k in ('slot','base','character_id')):
        return []
    common=dict(t=c['t'],lo=p['t'],slot=c['slot'],character_id=c['character_id'],action=c['action'],
                prior_action=p['action'],clock=c['clock'],frame_operand=c['frame_operand'],
                point=c['point_raw'],role=c['role'],freeze=c['freeze'])
    result=[]
    def add(kind,**kw):result.append(dict(common,kind=kind,**kw))
    if (a['packet_valid'] and b['packet_valid'] and p['action']==c['action'] and c['clock']>=p['clock']
            and a['damage_raw']==b['damage_raw'] and a['property_b_raw']==b['property_b_raw']
            and p['packet_a']==c['packet_a'] and b['registrations']>a['registrations']):
        add('registration',increment=b['registrations']-a['registrations'],damage_raw=b['damage_raw'],
            packet_flags_before=a['packet_flags'],packet_flags_after=b['packet_flags'])
    loss=None
    if a['hp'] is not None and b['hp'] is not None and a['max_hp']==b['max_hp']:
        loss=a['hp']-b['hp']
        if loss<0:add('hp_gain',amount=-loss)
    rising=[k for k in ('blockstun','hitstun','reaction') if b[k]>a[k]]
    if (loss is not None and loss>0) or rising:
        add('contact_observation',hp_loss=max(0,loss) if loss is not None else None,
            timer_increases=rising,hp_after=b['hp'],timers={k:b[k] for k in TIMERS})
    cleared=[k for k in TIMERS if a[k]>0 and b[k]==0]
    if p['freeze']>0 and c['freeze']==0:cleared.append('active_freeze')
    if cleared:add('timer_clear',cleared=cleared,remaining={k:b[k] for k in TIMERS})
    return result


class CombatEvidence:
    def __init__(self,limit=EDGE_LIMIT):
        self.rows=deque(maxlen=limit);self.counts=Counter();self.dropped=0
    def add(self,p,c):
        for e in edges(p,c):
            if len(self.rows)==self.rows.maxlen:self.dropped+=1
            self.rows.append(e);self.counts[e['kind']]+=1
    def export(self):
        return dict(events=list(self.rows),counts=dict(self.counts),dropped=self.dropped)


def correlate(lanes):
    """Bounded correlation among retained events only. No ownership verdict.
    Opposing registrations can be matched to multiple victims; never allocate damage.
    """
    coverage=sorted(lanes)
    regs=sorted((e for v in lanes.values() for e in v['events'] if e['kind']=='registration'
                 and e['t']-e['lo']<=MATCH_MAX_INTERVAL),key=lambda e:e['t'])
    times=[e['t'] for e in regs]
    contacts=sorted((e for v in lanes.values() for e in v['events'] if e['kind']=='contact_observation'),key=lambda e:e['t'])
    result=[]
    for c in contacts:
        opposing=[s for s in coverage if s[:2]!=c['slot'][:2]]
        candidates=[]
        if c['t']-c['lo']<=MATCH_MAX_INTERVAL:
            for r in regs[bisect_left(times,c['lo']-MATCH_SKEW):bisect_right(times,c['t']+MATCH_SKEW+MATCH_MAX_INTERVAL)]:
                if r['slot'] in opposing and r['lo']<=c['t']+MATCH_SKEW:
                    candidates.append(r)
        status=('Wide observation interval' if c['t']-c['lo']>MATCH_MAX_INTERVAL else
                'Opposing team not fully configured' if len(opposing)!=2 else
                'One observed direct candidate' if len(candidates)==1 else
                'Multiple observed direct candidates' if candidates else 'No observed direct candidate')
        result.append(dict(contact=c,candidates=candidates[:12],candidate_count=len(candidates),status=status))
    # Mark an observed registration reused by several contact observations.
    usage=Counter((r['slot'],r['t']) for x in result for r in x['candidates'])
    for x in result:x['shared_candidate']=any(usage[r['slot'],r['t']]>1 for r in x['candidates'])
    return dict(recorded_slots=coverage,contacts=result,retained_registration_edges=len(regs),
                contact_episodes=consolidate(result,lanes),
                interpretation='Host-time proximity only; direct packet registration precedes resolution. Missing candidates may be missed reads or projectile/other lanes. Not ownership, hit confirmation or frame advantage.')
