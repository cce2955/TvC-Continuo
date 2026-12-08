"""Read-only point selection and timing diagnostics; not frame advantage."""
MAX_AGE=.08
MAX_SKEW=.04

def team_view(lanes):
    # lanes = iterable of (slot, capture view); no game reads.
    states=[]
    for slot,v in lanes:
        st=v.get('last');age=v.get('age')
        if st is None or age is None or not 0<=age<=MAX_AGE or not v.get('running'):
            continue
        states.append((slot,st,age))
    if len(states)!=2 or len({s[0] for s in states})!=2 or len({s[0][:2] for s in states})!=1:
        return dict(point=None,status='Missing or stale teammate observation',roles=[])
    if abs(states[0][2]-states[1][2])>MAX_SKEW:
        return dict(point=None,status='Observation skew too large',roles=[])
    roles=[(slot,st.point_raw,st.role,st.partner_restriction) for slot,st,_ in states]
    points=[slot for slot,st,_ in states if st.point_raw==1]
    if any(st.point_raw not in (0,1) for _,st,_ in states) or len(points)!=1:
        return dict(point=None,status='Ambiguous point markers',roles=roles)
    mismatch=any(st.role!=st.point_raw for _,st,_ in states)
    return dict(point=points[0],status='Point marker unique; role differs' if mismatch else 'Point marker unique; roles agree',roles=roles)

def clock_state(st):
    if st is None:return 'Unavailable'
    if st.gate_2118 or st.freeze:return 'Native clock gate set'
    if st.delta==0:return 'Zero delta'
    return 'Gates clear; not actionability'
