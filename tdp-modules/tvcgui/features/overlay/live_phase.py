"""Display-only native phase observation, independent of static script timing.
No wall-clock estimates and no emulator writes. A missed sample does not prove
all intermediate frames were active, so mark the trace incomplete on gaps.
"""
TATSU_ENTRY={307:'L',308:'M',309:'H',323:'L',324:'M',325:'H'}
TATSU_SECTION={273:'START',274:'SPIN',275:'END'}

class LivePhaseTracker:
    def __init__(self):self.state={}
    def update(self, slot, sample, is_ryu=False):
        base=int(sample.get('base') or 0);cid=int(sample.get('char_id') or 0)
        aid=int(sample.get('action_id') or 0)&0x7fff;frame=max(0,int(sample.get('action_frame') or 0))
        mask=sample.get('hitbox_mask')
        if not base or aid<0x100:
            self.state.pop(slot,None);return None
        old=self.state.get(slot)
        if mask is None:
            if old:old['complete']=False
            return None
        active=bool(mask)
        same_actor=old and old['identity']==(base,cid)
        previous_action=old['action'] if same_actor else -1
        previous_frame=old['frame'] if same_actor else -1
        reset=same_actor and (aid!=previous_action or frame<previous_frame)
        chained=bool(is_ryu and same_actor and old.get('tatsu') and aid in TATSU_SECTION)
        start_new=not same_actor or (reset and not chained)
        if start_new:
            state={'identity':(base,cid),'tatsu':bool(is_ryu and aid in TATSU_ENTRY),
                   'strength':TATSU_ENTRY.get(aid,'') if is_ryu else '', 'elapsed':frame,'windows':[],
                   'active':False,'complete':frame<=1,'spin':0,'action':aid,'frame':frame}
            self.state[slot]=state
        else:
            state=old
            if reset:
                # Local frame counter has restarted inside this confirmed family.
                advance=max(1,frame+1)
            else:advance=max(0,frame-previous_frame)
            if advance>1:state['complete']=False
            state['elapsed']+=advance
        # Do not fill unsampled gaps with invented active frames. Edges from
        # the actual geometry mask define observed windows, not guessed totals.
        elapsed=state['elapsed'];windows=state['windows']
        if active:
            if windows and state['active'] and elapsed<=windows[-1][1]:
                windows[-1][1]=max(windows[-1][1],elapsed+1)
            elif not windows or elapsed>=windows[-1][1]:windows.append([elapsed,elapsed+1])
        if len(windows)>32:del windows[:-32];state['complete']=False
        state.update(action=aid,frame=frame,active=active)
        if not state['tatsu'] and not windows:return None
        label=TATSU_SECTION.get(aid,'START') if state['tatsu'] else ('ACTIVE' if active else 'GAP / REC')
        if state['tatsu'] and active:label='ACTIVE'
        return {'action':aid,'frame':elapsed,'windows':[list(x) for x in windows], 'active':active,
                'complete':state['complete'],'family':'Tatsu '+state['strength'] if state['tatsu'] else '',
                'section':TATSU_SECTION.get(aid,'Entry') if state['tatsu'] else '', 'label':label}
