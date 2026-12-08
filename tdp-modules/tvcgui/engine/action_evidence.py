"""Conservative transition evidence from adjacent, validated action observations.

No inference across known gaps, no qualification prediction from retained slots,
no claim that a candidate or adjacent action is a successful cancel.
"""
from collections import OrderedDict, Counter
from bisect import bisect_right

MAX_GAP = .08
MAX_ROUTES = 2048


def transition(previous, current):
    p, c = previous, current
    dt = c['t'] - p['t']
    if not 0 < dt <= MAX_GAP or any(p[k] != c[k] for k in ('slot','base','character_id')):
        return None
    changed = p['action'] != c['action']
    read = p['read_cursor'] != c['read_cursor']
    write = p['write_cursor'] != c['write_cursor']
    both_empty = not p['nonempty'] and not c['nonempty']
    collapsed = read and write and both_empty
    retained = c['slots'][p['read_cursor']] if read else None
    prior = p['slots'][p['read_cursor']] if read else None
    # The consumed slot could be stale, rewritten, or selected through another path.
    candidate = (retained['candidate'] + 0x100) & 0xffffffff if retained else None
    match = changed and candidate == c['action'] if read else False
    return dict(t=c['t'],interval_ms=round(dt*1000,3),slot=c['slot'],character_id=c['character_id'],
                source=p['action'],target=c['action'],action_changed=changed,
                source_clock=p['clock'],target_clock=c['clock'],source_frame=p['frame_operand'],target_frame=c['frame_operand'],
                source_delta=p['delta'],target_delta=c['delta'],freeze_before=p['freeze'],freeze_after=c['freeze'],
                freeze_transition=changed and p['freeze']>0 and c['freeze']>0,
                held_clock=p['freeze']>0 and c['freeze']>0 and not changed and abs(p['clock']-c['clock'])<1e-4,
                read_changed=read,write_changed=write,collapsed_queue=collapsed,
                retained_slot=retained,retained_slot_changed=retained!=prior if read else False,
                retained_action_candidate=candidate,candidate_matches_target=match,
                secondary_after=c['secondary'],role_before=p['role'],role_after=c['role'],
                point_before=p['point_raw'],point_after=c['point_raw'],request_before=p['partner_request'],request_after=c['partner_request'],
                restriction_before=p['partner_restriction'],restriction_after=c['partner_restriction'])


class Evidence:
    def __init__(self, limit=MAX_ROUTES):
        self.limit=limit;self.routes=OrderedDict();self.counts=Counter();self.route_overflow=0

    def add(self,p,c):
        e=transition(p,c)
        if e is None:return None
        for k in ('collapsed_queue','freeze_transition','held_clock','candidate_matches_target'):
            self.counts[k]+=int(e[k])
        if not e['action_changed']:return e
        key=(e['character_id'],e['source'],e['target'])
        r=self.routes.get(key)
        if r is None:
            if len(self.routes)>=self.limit:
                self.route_overflow+=1;return e
            r=dict(character_id=key[0],source=key[1],target=key[2],observations=0,
                   freeze_transitions=0,collapsed_queue=0,retained_candidate_matches=0,
                   min_source_clock=e['source_clock'],max_source_clock=e['source_clock'],
                   min_source_frame=e['source_frame'],max_source_frame=e['source_frame'],last_t=e['t'])
            self.routes[key]=r
        r['observations']+=1;r['freeze_transitions']+=int(e['freeze_transition'])
        r['collapsed_queue']+=int(e['collapsed_queue']);r['retained_candidate_matches']+=int(e['candidate_matches_target'])
        for field in ('clock','frame'):
            k='source_'+field; r['min_'+k]=min(r['min_'+k],e[k]);r['max_'+k]=max(r['max_'+k],e[k])
        r['last_t']=e['t']
        return e

    def export(self,recent_limit=None):
        routes=self.routes.values() if recent_limit is None else sorted(self.routes.values(),key=lambda r:r['last_t'],reverse=True)[:recent_limit]
        return dict(counts={k:self.counts[k] for k in ('collapsed_queue','freeze_transition','held_clock','candidate_matches_target')},
                    routes=[dict(r) for r in routes],route_overflow=self.route_overflow,
                    interpretation='Observed adjacent action routes, not validated cancel windows or causal proof.')


def replay(capture):
    """Offline A6 v1/v2 replay honoring explicit Baseline/Gap markers."""
    fences=sorted(e['t'] for e in capture.get('events',[]) if e['event'] in ('Gap','Baseline'))
    ev=Evidence();p=None
    for s in capture['samples']:
        if p is not None and bisect_right(fences,p['t'])==bisect_right(fences,s['t']):ev.add(p,s)
        p=s
    return ev.export()
