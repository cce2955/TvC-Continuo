"""Roll resource control: preserve native broom state, log all requests."""
import time
from roll_capture_memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,word,valid

class RollControls:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit
        self.jobs={};self.blocked={};self.locked=False;self.status='No modifiers active'
    def stop(self):
        self.jobs.clear();self.blocked.clear();self.status='Write uncertain; restart Dolphin' if self.locked else 'All modifiers off'
    def gap(self,reason):
        # An action transition is expected during play. Never write without a fresh sample.
        if not self.jobs:return
        if reason=='fighter/action changed during read':
            self.status='Waiting for a fresh fighter sample';return
        self.emit('roll_jobs_cancelled',reason=reason);self.stop()
    @staticmethod
    def ident(s,a):return (s['director'],s['mode'],a['slot'],a['base'],a['character_id'],a['hp_max'])
    def request(self,s,slot,kind,value,hold=False):
        self.emit('roll_request',slot=slot,resource=kind,value=value,hold=bool(hold))
        try:
            if self.locked:raise Reject('Write uncertain; restart Dolphin')
            a=next((a for a in (s or {}).get('actors',[]) if a['slot']==slot and a['character_id']==19),None)
            if not a:raise Reject('Select a live Roll fighter')
            if kind not in ('charge','puddles') or type(value) is not int or not 0<=value<=(1 if kind=='charge' else 5):raise Reject('Invalid Roll resource')
            k=(slot,kind);self.jobs[k]=(self.ident(s,a),value,hold,time.monotonic()+10);self.blocked.pop(k,None);self.status='Queued for standing idle'
        except Reject as e:
            self.emit('roll_request_rejected',slot=slot,resource=kind,reason=str(e));raise
    def current(self,s,a,kind,require_idle=True):
        r=self.read;p=int(a['base'],16);d=int(s['director'],16);i=SLOTS.index(a['slot'])
        if not valid(p,0x4664) or not valid(d,0x40):raise Reject('Invalid pointers')
        if (r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=s['mode'] or word(r,d+12)!=4 or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=19 or word(r,p+0x24)!=a['hp_max'] or not 0<word(r,p+0x28)<=a['hp_max']):raise Reject('Fighter or battle changed')
        if require_idle and (word(r,p+0x44a0)!=1 or word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0 or any(word(r,p+o) for o in (0x1204,0x1210,0x211c,0x2120,0x4488))):raise Reject('Waiting for active standing idle')
        addr=p+(0x4600 if kind=='charge' else 0x4604);n=word(r,addr)
        if kind=='charge' and n&~3:raise Reject('Unexpected broom flags')
        if kind=='puddles' and n>5:raise Reject('Unexpected puddle count')
        return addr,n
    def tick(self,s):
        if self.locked:return
        if not s:self.stop();return
        for (slot,kind),(ident,value,hold,deadline) in list(self.jobs.items()):
            k=(slot,kind)
            a=next((a for a in s['actors'] if a['slot']==slot and a['character_id']==19),None)
            if not a or self.ident(s,a)!=ident or (not hold and time.monotonic()>deadline):
                self.jobs.pop(k,None);self.blocked.pop(k,None);self.status='Stopped: fighter changed or request expired';self.emit('roll_request_cancelled',slot=slot,resource=kind,reason=self.status);continue
            try:
                raw=a['roll']['power_flags' if kind=='charge' else 'puddle_stacks_raw']
                if hold and (raw&1 if kind=='charge' else raw)==value:continue
                addr,n=self.current(s,a,kind)
                target=(n|1 if value else n&~1) if kind=='charge' else value
                if n!=target:
                    if self.current(s,a,kind)!=(addr,n):raise Reject('Resource changed before write')
                    self.locked=True
                    self.emit('roll_write_attempt',slot=slot,resource=kind,old=n,new=target,address=hex(addr))
                    if not self.write(addr,target):raise Reject('Write failed')
                    check_addr,check=self.current(s,a,kind,require_idle=False)
                    if check_addr!=addr or (check&1 if kind=='charge' else check)!=value:raise Reject('Readback uncertain')
                    self.locked=False;self.emit('roll_write_verified',slot=slot,resource=kind,value=check)
                self.blocked.pop(k,None)
                self.status=('Holding ' if hold else 'Set ')+(('charged broom' if value else 'normal broom') if kind=='charge' else f'{value} puddle stacks')
                if not hold:self.jobs.pop(k,None)
            except Exception as e:
                self.status=str(e)
                if self.blocked.get(k)!=str(e):
                    self.emit('roll_request_blocked',slot=slot,resource=kind,reason=str(e),action=a['action'],raw=a['roll']);self.blocked[k]=str(e)
                if self.locked:self.stop();break
