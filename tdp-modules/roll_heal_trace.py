"""Passive heal trace: distinguish observed recovery from transient native requests."""
from collections import Counter

class HealTrace:
    def __init__(self):
        self.previous=None; self.active={}; self.completed=0
    def reset(self):
        self.previous=None; self.active.clear()
    def tick(self,s):
        t=s['host_monotonic_ns']; out=[]
        prev=self.previous; self.previous=s
        if not prev or (prev['director'],prev['mode'])!=(s['director'],s['mode']) or t-prev['host_monotonic_ns']>250_000_000:
            self.active.clear();return out
        old={(a['slot'],a['base'],a['character_id']):a for a in prev['actors']}
        roll_super=any(a['character_id']==19 and a['action']==0x160 for a in s['actors'])
        live=set()
        for a in s['actors']:
            k=(a['slot'],a['base'],a['character_id']);live.add(k);p=old.get(k)
            if not p: self.active.pop(k,None);continue
            delta=a['hp']-p['hp']; n=a['health_native']; job=self.active.get(k)
            if roll_super and (delta>0 or n['hp_adjust']>0):
                if job is None:
                    job=dict(slot=a['slot'],character_id=a['character_id'],start_ns=prev['host_monotonic_ns'],start_hp=p['hp'],start_pool=p['hp_pool'],last_ns=t,end_hp=a['hp'],end_pool=a['hp_pool'],positive_deltas=Counter(),adjust_samples=Counter(),pool_adjust_samples=Counter(),expand_samples=Counter())
                    self.active[k]=job
                job.update(last_ns=t,end_hp=a['hp'],end_pool=a['hp_pool'])
                if delta>0: job['positive_deltas'][delta]+=1
                if n['hp_adjust']: job['adjust_samples'][n['hp_adjust']]+=1
                if n['pool_adjust']:job['pool_adjust_samples'][n['pool_adjust']]+=1
                if n['pool_expand']:job['expand_samples'][n['pool_expand']]+=1
            elif job and (not roll_super or t-job['last_ns']>150_000_000 or delta<0):
                self.active.pop(k); self.completed+=1
                out.append(dict(job,net_hp=job['end_hp']-job['start_hp'],duration_ms=round((job['last_ns']-job['start_ns'])/1e6,2),classification='recovery observed during Roll super; not proof of causation'))
        for k in list(self.active):
            if k not in live:self.active.pop(k)
        return out
