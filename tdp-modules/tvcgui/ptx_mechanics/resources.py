"""Standard character resources, bound to a validated actor, never a raw user address.
Saki +460C is a native ammo selector; Polimar +4608 is the candidate stock word
reconstructed from native script operations. See integration notes for provenance.
"""
from .memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,word,valid
from .ammo import identity

FIELDS={4:(0x4608,3),20:(0x460c,4)}
AMMO_NAMES={0:'Normal shot',1:'Shotgun',2:'Electric shot',3:'Power ammo',4:'Enhanced power ammo'}
AMMO_SHORT={0:'Normal',1:'Shotgun',2:'Electric',3:'Power',4:'Enhanced power'}

def value_name(cid,n):
    return AMMO_NAMES.get(n,f'Unknown ({n})') if cid==20 else f'{n} emblem' + ('' if n==1 else 's') if isinstance(n,int) else 'Unknown emblems'

class StandardResources:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit
        self.jobs={};self.status={};self.locked=False
    def stop(self,slot):
        self.jobs.pop(slot,None);self.status[slot]='Auto-restore off'
    def clear(self):
        self.jobs.clear();self.status.clear()
    def request(self,s,slot,value,hold=False):
        if self.locked:raise Reject('Resource writes locked; restart Dolphin')
        a=next((a for a in (s or {}).get('actors',[]) if a['slot']==slot and a['character_id'] in FIELDS),None)
        if not a:raise Reject('No supported fighter in selected slot')
        _,maximum=FIELDS[a['character_id']]
        if type(value) is not int or not 0<=value<=maximum:raise Reject('Invalid resource value')
        self.jobs[slot]=(identity(s,a),value,bool(hold));self.status[slot]=f'Queued: {value_name(a["character_id"],value)} — waiting for active idle'
    def current(self,s,a):
        r=self.read;p=int(a['base'],16);d=int(s['director'],16);i=SLOTS.index(a['slot']);cid=a['character_id'];off,maximum=FIELDS[cid]
        if not valid(p,0x4664) or not valid(d,0x40):raise Reject('Invalid pointers')
        if (r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=s['mode'] or word(r,d+12)!=4 or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=cid or word(r,p+0x24)!=a['hp_max'] or not 0<word(r,p+0x28)<=a['hp_max']):raise Reject('Fighter or battle changed')
        if word(r,p+0x44a0)!=1 or word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0:raise Reject('Waiting for active standing idle fighter')
        if any(word(r,p+o) for o in (0x1204,0x1210,0x211c,0x2120,0x4488)):raise Reject('Waiting for reaction to finish')
        n=word(r,p+off)
        if not 0<=n<=maximum:raise Reject('Resource outside expected range; no write')
        return p+off,n
    def tick(self,s):
        if not s:
            self.clear();return
        if self.locked:return
        for slot,(ident,value,hold) in list(self.jobs.items()):
            a=next((a for a in s['actors'] if a['slot']==slot and a['character_id'] in FIELDS),None)
            if not a or identity(s,a)!=ident:
                self.stop(slot);self.status[slot]='Stopped: fighter or battle changed';continue
            if a.get('mechanic_value')==value and hold:
                self.status[slot]=f'Holding {value_name(a["character_id"],value)} at idle';continue
            try:
                addr,n=self.current(s,a)
                if n!=value:
                    addr2,n2=self.current(s,a)
                    if addr2!=addr or n2!=n:raise Reject('Resource changed before write')
                    self.locked=True
                    self.emit('resource_attempt',slot=slot,cid=a['character_id'],address=f'0x{addr:08X}',old=n,new=value)
                    if not self.write(addr,value):raise Reject('Resource write failed')
                    if self.current(s,a)!=(addr,value):raise Reject('Resource readback uncertain')
                    self.locked=False
                    self.emit('resource_verified',slot=slot,value=value)
                self.status[slot]=('Holding ' if hold else 'Set ')+value_name(a['character_id'],value)
                if not hold:self.jobs.pop(slot,None)
            except Exception as e:
                if self.locked:
                    self.jobs.clear();self.status[slot]='Write uncertain; restart Dolphin: '+str(e);break
                self.status[slot]=str(e)
    def view(self,s):
        return [dict(slot=a['slot'],cid=a['character_id'],name=a['name'],value=a.get('mechanic_value'),status=self.status.get(a['slot'],'Auto-restore off'),job=self.jobs.get(a['slot'],(None,None,False))[1:]) for a in (s or {}).get('actors',[]) if a['character_id'] in FIELDS]
