"""Conservative grouping of complementary observations; never a hit counter."""
from collections import Counter, defaultdict

MAX_SPAN = .05


def _keys(row):
    return {(r['slot'],r['t']) for r in row['candidates']}


def _can_pair(a,b,barriers):
    x,y=a['contact'],b['contact']
    # Only a reaction-only observation followed by a damage-only observation.
    # Exact shared sample boundary prevents joining across missing observations.
    if not (x.get('hp_loss') == 0 and x.get('timer_increases') and
            isinstance(y.get('hp_loss'),int) and y['hp_loss']>0 and not y.get('timer_increases')):return False
    if not (0 < y['t']-x['lo'] <= MAX_SPAN and x['t']==y['lo'] and
            x['character_id']==y['character_id'] and x['action']==y['prior_action'] and
            x['hp_after'] is not None and y['hp_after'] is not None and
            x['hp_after']-y['hp_after']==y['hp_loss']):return False
    if any(x['t']<=e['t']<=y['t'] for e in barriers):return False
    if any(r['candidate_count']>1 for r in (a,b)):return False
    ka,kb=_keys(a),_keys(b)
    if ka and kb and ka!=kb:return False
    # Require freeze publication continuity, or a common registration.
    pending=x['timers']['pending_freeze'];after=y['timers']['pending_freeze']
    freeze_match=pending>0 and (after==pending or (after==0 and 0<y['freeze']<=pending))
    return bool(freeze_match or (ka and ka==kb))


def consolidate(contacts,lanes):
    per=defaultdict(list)
    for row in contacts:per[row['contact']['slot']].append(row)
    out=[]
    for slot,items in per.items():
        barriers=[e for e in lanes[slot]['events'] if e['kind']=='hp_gain' or
                  (e['kind']=='timer_clear' and any(k in ('hitstun','blockstun','reaction') for k in e['cleared']))]
        i=0
        while i<len(items):
            members=[items[i]];i+=1
            if i<len(items) and _can_pair(members[0],items[i],barriers):members.append(items[i]);i+=1
            edges=[m['contact'] for m in members];candidates={}
            for m in members:
                for r in m['candidates']:candidates[(r['slot'],r['t'])]=r
            # Preserve incomplete/ambiguous single observations and original evidence.
            if len(members)==1:status=members[0]['status'];count=members[0]['candidate_count']
            else:
                count=len(candidates)
                status=('Grouped; one direct candidate' if count==1 else 'Grouped; no direct candidate')
                if len([s for s in lanes if s[:2]!=slot[:2]])!=2:status='Grouped; opposing team incomplete'
            losses=[e['hp_loss'] for e in edges if e.get('hp_loss') is not None]
            out.append(dict(slot=slot,lo=edges[0]['lo'],t=edges[-1]['t'],observation_count=len(edges),
                hp_loss=sum(losses) if losses else None,timer_increases=sorted({k for e in edges for k in e.get('timer_increases',[])}),
                status=status,candidates=list(candidates.values()),candidate_count=count,observations=edges))
    out.sort(key=lambda x:x['t'])
    usage=Counter((r['slot'],r['t']) for x in out for r in x['candidates'])
    for x in out:x['shared_candidate']=any(usage[r['slot'],r['t']]>1 for r in x['candidates'])
    return dict(episodes=out,raw_observations=len(contacts),grouped_pairs=sum(x['observation_count']==2 for x in out),
                interpretation='Complementary observations grouped conservatively; not confirmed hits, attack ownership, or score events.')
