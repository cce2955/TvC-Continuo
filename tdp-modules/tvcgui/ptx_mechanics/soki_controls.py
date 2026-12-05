"""Experimental Soki controls. Never force the transformation flag or soul entities."""
import time
from .memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,word,valid

class SokiControls:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit
        self.jobs={};self.locked=False;self.status='No modifiers active';self.blocked={};self.combat_floor=False;self.write_counts={'souls':0,'floor':0}
    @staticmethod
    def ident(s,a):return (s['director'],s['mode'],a['slot'],a['base'],a['character_id'],a['hp_max'])
    def stop(self):
        self.jobs.clear();self.blocked.clear();self.status='Write uncertain; restart game' if self.locked else 'All modifiers off'
    def stop_floor(self):
        for k in list(self.jobs):
            if k[1]=='floor':
                self.jobs.pop(k,None);self.blocked.pop(k,None)
        self.status='Write uncertain; restart game' if self.locked else 'Meter floor off (other controls unchanged)'
        self.emit('soki_floor_off')
    def gap(self,reason):
        if 'changed during read' not in str(reason):self.stop()
    def request(self,s,slot,kind,value,hold=False):
        self.emit('soki_request',slot=slot,resource=kind,value=value,hold=bool(hold))
        if self.locked:raise Reject('Write uncertain; restart game')
        a=next((a for a in (s or {}).get('actors',[]) if a['slot']==slot and a['character_id']==21),None)
        if not a:raise Reject('Select live Soki')
        if type(value) is not int or not ((kind=='souls' and 0<=value<=7) or (kind=='floor' and 1000<=value<=50000 and hold)):raise Reject('Invalid resource')
        if not a['resource_raw']['45FC']&1:raise Reject('Transform naturally first')
        self.jobs[(slot,kind)]=(self.ident(s,a),value,bool(hold),time.monotonic()+15)
        self.status='Queued for transformed standing idle'
    def current(self,s,a,kind,idle=True):
        r=self.read;p=int(a['base'],16);d=int(s['director'],16);i=SLOTS.index(a['slot'])
        if not valid(p,0x4664) or not valid(d,0x40):raise Reject('Invalid pointer')
        if (r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=s['mode'] or word(r,d+12)!=4 or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=21 or word(r,p+0x24)!=a['hp_max'] or not 0<word(r,p+0x28)<=a['hp_max']):raise Reject('Fighter or battle changed')
        if not word(r,p+0x45fc)&1 or word(r,p+0x4638)!=0:raise Reject('Waiting for stable transformed state')
        if kind=='floor' and self.combat_floor:
            action=word(r,p+0x1e8);queued=word(r,p+0x20c)
            if word(r,p+0x44a0)!=1 or not 1<=action<0x160 or queued!=0:
                raise Reject('Combat floor waiting for active non-super action')
        elif idle and (word(r,p+0x44a0)!=1 or word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0 or any(word(r,p+o) for o in (0x1204,0x1210,0x211c,0x2120,0x4488))):raise Reject('Waiting for active standing idle')
        addr=p+(0x4614 if kind=='souls' else 0x4c);n=word(r,addr)
        if n>(7 if kind=='souls' else 50000):raise Reject('Unvalidated resource value')
        return addr,n
    def tick(self,s):
        if self.locked:return
        for k,(ident,value,hold,deadline) in list(self.jobs.items()):
            slot,kind=k;a=next((a for a in s['actors'] if a['slot']==slot and a['character_id']==21),None)
            if not a or self.ident(s,a)!=ident or not a['resource_raw']['45FC']&1 or a['resource_raw']['4638'] or (not hold and time.monotonic()>deadline):
                self.jobs.pop(k,None);self.blocked.pop(k,None);self.status='Disarmed: transformation ended, super active, target changed or request expired';self.emit('soki_disarmed',slot=slot,resource=kind,reason=self.status);continue
            try:
                addr,n=self.current(s,a,kind)
                target=value if kind=='souls' else max(n,value)
                if n!=target:
                    if self.current(s,a,kind)!=(addr,n):raise Reject('Resource changed before write')
                    self.locked=True;self.emit('soki_write_attempt',slot=slot,resource=kind,address=hex(addr),old=n,new=target)
                    if not self.write(addr,target):raise Reject('Write failed')
                    _,check=self.current(s,a,kind,idle=False)
                    # Meter can drain one native tick between write and readback.
                    if check!=target and not (kind=='floor' and check==target-100):raise Reject('Readback uncertain')
                    self.locked=False;self.write_counts[kind]+=1;self.emit('soki_write_verified',slot=slot,resource=kind,value=check)
                self.blocked.pop(k,None);self.status=('Holding ' if hold else 'Set ')+(f'{value} collected souls' if kind=='souls' else f'meter floor {value/10000:g} bars ({"combat" if self.combat_floor else "idle only"})')
                if not hold:self.jobs.pop(k,None)
            except Exception as e:
                self.status=str(e)
                if self.blocked.get(k)!=str(e):self.emit('soki_blocked',slot=slot,resource=kind,reason=str(e));self.blocked[k]=str(e)
                if self.locked:self.stop();break
